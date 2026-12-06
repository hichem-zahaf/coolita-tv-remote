"""Coolink protocol client for Coolita/Skyworth TV control."""

import asyncio
import base64
import ipaddress
import json
import logging
import os
import socket
import struct
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import websockets
from zeroconf import InterfaceChoice, ServiceBrowser, ServiceListener, Zeroconf

logger = logging.getLogger("coolink")

# Optional hint. When empty the TV is located by mDNS and/or a LAN scan, which
# is what you want on a DHCP network where the TV's address changes.
TV_IP = os.getenv("TV_IP", "").strip()
MDNS_SERVICE = "_coolink._tcp.local."
DEVICE_NAME = os.getenv("DEVICE_NAME", "Smart_B0B1")

# Ports the Coolink service has been observed on. mDNS advertises the live one.
COOLINK_PORTS = (36233, 65432)

# Never sweep more than this many addresses per interface; a home LAN is /24.
MAX_SCAN_HOSTS = 1024
SCAN_WORKERS = 128

# ioctl / struct helpers for reading interface addresses on Linux.
SIOCGIFADDR = 0x8915
SIOCGIFNETMASK = 0x891B


def source_ip_for(target: str) -> str | None:
    """Local IPv4 address the kernel would use to reach `target`.

    Uses a connected UDP socket, so no packet is actually sent.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((target, 9))
            return s.getsockname()[0]
    except OSError:
        return None


def vi(n: int) -> bytes:
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])


def ld(tag: int, payload) -> bytes:
    if isinstance(payload, str):
        payload = payload.encode()
    return vi((tag << 3) | 2) + vi(len(payload)) + payload


def lv(tag: int, n: int) -> bytes:
    return vi((tag << 3) | 0) + vi(n)


def decode_bind_ports(b64_str: str) -> int:
    """Decode mDNS bindPorts TXT to extract the Coolink port.

    Protobuf structure (3 levels deep):
      field 1 = device name (string)
      field 2 = nested message
        field 2 = nested message
          field 2 = port (varint)
    """
    # The TXT value is URL-safe base64 and may be unpadded.
    raw = base64.urlsafe_b64decode(b64_str + "=" * (-len(b64_str) % 4))
    i = 0

    def rv(buf, idx):
        v, s = 0, 0
        while True:
            x = buf[idx]
            idx += 1
            v |= (x & 0x7F) << s
            if not (x & 0x80):
                return v, idx
            s += 7

    # Level 1: field 1 = name (string)
    key, i = rv(raw, i)
    ln, i = rv(raw, i)
    i += ln  # skip name

    # Level 1: field 2 = nested message (length-delimited)
    key, i = rv(raw, i)
    ln, i = rv(raw, i)
    level2 = raw[i:i + ln]
    i += ln

    # Level 2: field 2 = nested message (length-delimited)
    j = 0
    key, j = rv(level2, j)
    ln, j = rv(level2, j)
    level3 = level2[j:j + ln]
    j += ln

    # Level 3: field 2 = port (varint, wire type 0)
    # level3 = [tag, varint...]
    k = 0
    key, k = rv(level3, k)  # consume tag
    val, k = rv(level3, k)  # read varint
    return val


def _ioctl_ipv4(ifname: str, request: int) -> str | None:
    """Read an IPv4 address/netmask attached to `ifname` (Linux only)."""
    try:
        import fcntl
    except ImportError:
        return None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            packed = struct.pack("256s", ifname[:15].encode())
            result = fcntl.ioctl(s.fileno(), request, packed)
        except OSError:
            return None
        return socket.inet_ntoa(result[20:24])


def _default_route_interfaces() -> list[str]:
    """Interfaces carrying a default route, from /proc/net/route."""
    try:
        with open("/proc/net/route", encoding="ascii") as f:
            rows = f.read().splitlines()[1:]
    except OSError:
        return []
    names = []
    for row in rows:
        parts = row.split()
        if len(parts) >= 2 and parts[1] == "00000000" and parts[0] not in names:
            names.append(parts[0])
    return names


def candidate_networks() -> list[ipaddress.IPv4Network]:
    """Local IPv4 subnets that may host the TV.

    Ethernet and Wi-Fi interfaces attached to a default route are considered,
    so a wired PC can still find a TV that is on the wireless side of the same
    router. Docker bridge networks are ignored because they carry no default
    route.
    """
    networks: list[ipaddress.IPv4Network] = []
    for ifname in _default_route_interfaces():
        ip = _ioctl_ipv4(ifname, SIOCGIFADDR)
        mask = _ioctl_ipv4(ifname, SIOCGIFNETMASK)
        if not ip or not mask:
            continue
        try:
            network = ipaddress.ip_interface(f"{ip}/{mask}").network
        except ValueError:
            continue
        # Do not sweep a /16 or larger; a /24 around our own address is enough.
        if network.num_addresses > MAX_SCAN_HOSTS:
            network = ipaddress.ip_network(f"{ip}/24", strict=False)
        if network not in networks:
            networks.append(network)
    if not networks:
        fallback = source_ip_for("8.8.8.8")
        if fallback:
            networks.append(ipaddress.ip_network(f"{fallback}/24", strict=False))
    return networks


def port_open(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_for_coolink() -> list[tuple[str, int]]:
    """TCP-scan the local subnets for a host exposing a Coolink port."""
    targets: list[tuple[str, int]] = []
    for network in candidate_networks():
        targets.extend((str(host), port) for host in network.hosts() for port in COOLINK_PORTS)
    if not targets:
        return []

    found: list[tuple[str, int]] = []
    with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as pool:
        results = pool.map(lambda target: (target, port_open(*target)), targets)
        for (host, port), ok in results:
            if ok:
                found.append((host, port))
    return found


class CoolinkClient:
    def __init__(self, on_status: Callable | None = None):
        self.ws = None
        self.ip: str | None = None
        self.port = None
        self.device_name = DEVICE_NAME
        self.connected = False
        self.on_status = on_status
        self._running = False
        self._task = None
        self._zc = None
        self._browser = None
        self._failures = 0
        # Only one request may use the websocket at a time: two concurrent
        # recv() calls on the same connection raise RuntimeError.
        self._request_lock = asyncio.Lock()
        self._connect_lock = asyncio.Lock()

    def _configured_ips(self) -> list[str]:
        return [TV_IP] if TV_IP else []

    def _local_ip_for_discovery(self) -> str | None:
        return source_ip_for(self.ip or TV_IP or "8.8.8.8")

    async def discover(self) -> tuple[str, int] | None:
        """Locate the TV's address and Coolink port.

        Order: configured IP, then mDNS, then a TCP sweep of the local
        subnets. The sweep is what makes this work on networks where the TV
        does not answer mDNS or where the wired and wireless clients are not
        bridged for multicast.
        """
        loop = asyncio.get_event_loop()

        # 1. A manually configured IP is the fastest hint, but DHCP may have
        #    moved the TV since it was written down, so verify it first.
        for host in self._configured_ips():
            for port in COOLINK_PORTS:
                if await loop.run_in_executor(None, port_open, host, port):
                    if await self._looks_like_tv(host, port):
                        logger.info("Found TV at %s:%d (configured TV_IP)", host, port)
                        return host, port
            logger.info("Configured TV_IP %s did not answer; scanning the LAN", host)

        # 2. mDNS advertisement. Often blocked between wired and wireless.
        found = await self._mdns_discover()
        if found and await self._looks_like_tv(*found):
            logger.info("Found TV at %s:%d (mDNS)", *found)
            return found

        # 3. Sweep the local subnets for an open Coolink port.
        logger.info("Scanning local network for the Coolink service…")
        candidates = await loop.run_in_executor(None, scan_for_coolink)
        for host, port in candidates:
            if await self._looks_like_tv(host, port):
                logger.info("Found TV at %s:%d (LAN scan)", host, port)
                return host, port
        return None

    async def _mdns_discover(self) -> tuple[str, int] | None:
        """Browse _coolink._tcp.local. and return (ipv4, port)."""
        import threading

        result: dict[str, tuple[str, int] | None] = {"found": None}

        def _discover():
            found_event = threading.Event()

            class Listener(ServiceListener):
                def add_service(self, zc, type_, name):
                    info = zc.get_service_info(type_, name, timeout=3000)
                    if not info:
                        return
                    port = None
                    if info.properties:
                        props = {k.decode(): v.decode() for k, v in info.properties.items()}
                        bp = props.get("bindPorts")
                        if bp:
                            try:
                                port = decode_bind_ports(bp)
                                logger.info(
                                    "mDNS discovered port %d (bindPorts=%s)", port, bp
                                )
                            except Exception as e:
                                logger.warning("Failed to decode bindPorts: %s", e)
                    if port is None and info.port:
                        port = info.port
                    if port is None:
                        return
                    ipv4 = next(
                        (a for a in info.parsed_addresses() if ":" not in a), None
                    )
                    if not ipv4:
                        return
                    result["found"] = (ipv4, port)
                    found_event.set()

                def update_service(self, zc, type_, name):
                    pass

                def remove_service(self, zc, type_, name):
                    pass

            zc = None
            try:
                # Scope mDNS to the interface that reaches the TV. Joining the
                # multicast group on every interface (docker bridges, VPNs, ...)
                # can exceed net.ipv4.igmp_max_memberships and fail with ENOBUFS.
                lan_ip = self._local_ip_for_discovery()
                try:
                    zc = Zeroconf(interfaces=[lan_ip] if lan_ip else InterfaceChoice.Default)
                except OSError as e:
                    logger.warning(
                        "Scoped mDNS setup failed (%s); retrying with default interface", e
                    )
                    zc = Zeroconf(interfaces=InterfaceChoice.Default)
                browser = ServiceBrowser(zc, MDNS_SERVICE, Listener())
                found_event.wait(timeout=3.0)
                browser.cancel()
            except Exception as e:
                logger.warning("mDNS discovery failed: %s", e)
            finally:
                if zc is not None:
                    try:
                        zc.close()
                    except Exception:
                        pass

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _discover)
        return result["found"]

    async def _looks_like_tv(self, host: str, port: int) -> bool:
        """Open the Coolink socket and confirm the device description."""
        url = f"ws://{host}:{port}/device/{self.device_name}/ws"
        try:
            ws = await websockets.connect(url, open_timeout=3, max_size=2**24)
        except Exception:
            return False
        try:
            data = await asyncio.wait_for(ws.recv(), timeout=3)
        except Exception:
            data = b""
        finally:
            try:
                await ws.close()
            except Exception:
                pass
        text = data.decode("utf-8", "replace").lower()
        return "coolink" in text or "coolita" in text

    async def connect(self):
        """Connect to the TV, unless another coroutine already did."""
        async with self._connect_lock:
            if self.connected and self.ws is not None:
                return
            await self._connect()

    async def _connect(self):
        """Locate the TV if needed and open the websocket."""
        if self.ip is None or self.port is None:
            try:
                found = await self.discover()
            except Exception as e:
                # Discovery must never block the rest of the app.
                logger.warning("TV discovery failed: %s", e)
                found = None
            if found is None:
                raise ConnectionError("Could not find a Coolink TV on the local network")
            self.ip, self.port = found

        url = f"ws://{self.ip}:{self.port}/device/{self.device_name}/ws"
        logger.info("Connecting to %s", url)
        self.ws = await websockets.connect(url, open_timeout=10, max_size=2**24)
        # Read device description
        init = await asyncio.wait_for(self.ws.recv(), timeout=5)
        logger.info("Received device description (%d bytes)", len(init))
        self.connected = True
        if self.on_status:
            self.on_status(True, self.port)

    async def disconnect(self):
        self.connected = False
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass
            self.ws = None
        if self.on_status:
            self.on_status(False, self.port)

    async def send_key(self, keycode: int) -> dict:
        """Send an inject_keycode action."""
        params = json.dumps({"keyCode": keycode})
        da = ld(1, "coolink:serviceId:remote-ctrl-service-id") + ld(2, "inject_keycode") + ld(3, params) + lv(4, 1)
        msg = ld(2, da)
        return await self._request(msg)

    async def send_voice(self, text: str) -> dict:
        """Send a voice_ctrl action."""
        params = json.dumps({"text": text})
        da = ld(1, "coolink:serviceId:remote-ctrl-service-id") + ld(2, "voice_ctrl") + ld(3, params) + lv(4, 1)
        msg = ld(2, da)
        return await self._request(msg)

    async def _request(self, msg: bytes) -> dict:
        """Send one message and wait for its reply, one request at a time."""
        async with self._request_lock:
            if not self.connected or self.ws is None:
                await self.ensure_connected()
            try:
                await self.ws.send(msg)
                return await self._wait_response()
            except websockets.ConnectionClosed:
                # Reconnect once, then replay the request.
                self.connected = False
                await self.connect()
                await self.ws.send(msg)
                return await self._wait_response()

    async def _wait_response(self, timeout: float = 5.0) -> dict:
        end = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < end:
            try:
                r = await asyncio.wait_for(self.ws.recv(), timeout=1.5)
                # Parse response: Msg tag 5 -> DeviceActionResp
                text = r.decode("utf-8", "replace")
                # Extract JSON from the response
                import re
                m = re.search(r'\{[^}]*"code"\s*:\s*\d+[^}]*\}', text)
                if m:
                    return json.loads(m.group())
                return {"raw": text[:200]}
            except asyncio.TimeoutError:
                continue
            except websockets.ConnectionClosed:
                self.connected = False
                if self.on_status:
                    self.on_status(False, self.port)
                raise
        return {"code": -1, "error": "timeout"}

    async def ensure_connected(self):
        if not self.connected or self.ws is None:
            await self.connect()
        # Test connection
        try:
            await self.ws.ping()
        except Exception:
            self.connected = False
            await self.connect()

    def run_forever(self):
        self._running = True
        self._task = asyncio.ensure_future(self._run_loop())

    async def _run_loop(self):
        while self._running:
            try:
                if not self.connected:
                    await self.connect()
                self._failures = 0
                await asyncio.sleep(5)
                # Keep alive
                if self.ws:
                    await self.ws.ping()
            except Exception as e:
                logger.error("Connection error: %s", e)
                self._failures += 1
                self.connected = False
                if self.on_status:
                    self.on_status(False, self.port)
                # A restarted TV may listen on a different address (DHCP) or
                # port (mDNS). Forget both so the next attempt re-discovers.
                if self._failures >= 3:
                    self.ip = None
                    self.port = None
                # Back off so a TV that is off does not trigger a LAN sweep
                # every few seconds forever.
                await asyncio.sleep(min(3 * self._failures, 30))

    def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()


# Key code mapping
KEY_CODES = {
    "home": 3,
    "back": 4,
    "up": 19,
    "down": 20,
    "left": 21,
    "right": 22,
    "ok": 23,
    "enter": 66,
    "volume_up": 24,
    "volume_down": 25,
    "menu": 82,
    "media_next": 87,
    "media_prev": 88,
    "media_play": 126,
    "media_pause": 127,
    "settings": 100,
}
