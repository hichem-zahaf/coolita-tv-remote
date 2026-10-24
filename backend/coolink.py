"""Coolink protocol client for Coolita/Skyworth TV control."""

import asyncio
import base64
import json
import logging
import os
import socket
from collections.abc import Callable

import websockets
from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

logger = logging.getLogger("coolink")

TV_IP = os.getenv("TV_IP", "192.168.100.158")
MDNS_SERVICE = "_coolink._tcp.local."
DEVICE_NAME = os.getenv("DEVICE_NAME", "Smart_B0B1")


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
    raw = base64.b64decode(b64_str + "==")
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


class CoolinkClient:
    def __init__(self, on_status: Callable | None = None):
        self.ws = None
        self.port = None
        self.connected = False
        self.on_status = on_status
        self._running = False
        self._task = None
        self._zc = None
        self._browser = None

    async def discover_port(self) -> int | None:
        """Discover the Coolink port via mDNS (runs in thread to avoid blocking)."""
        import threading

        result = {"port": None}

        def _discover():
            found_event = threading.Event()

            class Listener(ServiceListener):
                def add_service(self, zc, type_, name):
                    info = zc.get_service_info(type_, name, timeout=3000)
                    if info and info.properties:
                        props = {k.decode(): v.decode() for k, v in info.properties.items()}
                        bp = props.get("bindPorts")
                        if bp:
                            try:
                                port = decode_bind_ports(bp)
                                logger.info("mDNS discovered port %d (bindPorts=%s)", port, bp)
                                result["port"] = port
                                found_event.set()
                            except Exception as e:
                                logger.warning("Failed to decode bindPorts: %s", e)
                                if info.port:
                                    result["port"] = info.port
                                    found_event.set()
                        elif info.port:
                            result["port"] = info.port
                            found_event.set()

                def update_service(self, zc, type_, name):
                    pass

                def remove_service(self, zc, type_, name):
                    pass

            zc = Zeroconf()
            browser = ServiceBrowser(zc, MDNS_SERVICE, Listener())
            found_event.wait(timeout=8.0)
            browser.cancel()
            zc.close()

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _discover)
        return result["port"]

    async def connect(self):
        """Connect to the TV. Discovers port if needed."""
        if self.port is None:
            self.port = await self.discover_port()
        if self.port is None:
            # Fallback: try common ports
            for p in [36233, 65432]:
                try:
                    s = socket.create_connection((TV_IP, p), timeout=2)
                    s.close()
                    self.port = p
                    break
                except Exception:
                    continue
        if self.port is None:
            raise ConnectionError("Could not discover Coolink port")

        url = f"ws://{TV_IP}:{self.port}/device/{DEVICE_NAME}/ws"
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
        await self.ws.send(msg)
        return await self._wait_response()

    async def send_voice(self, text: str) -> dict:
        """Send a voice_ctrl action."""
        params = json.dumps({"text": text})
        da = ld(1, "coolink:serviceId:remote-ctrl-service-id") + ld(2, "voice_ctrl") + ld(3, params) + lv(4, 1)
        msg = ld(2, da)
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
                await asyncio.sleep(5)
                # Keep alive
                if self.ws:
                    await self.ws.ping()
            except Exception as e:
                logger.error("Connection error: %s", e)
                self.connected = False
                if self.on_status:
                    self.on_status(False, self.port)
                await asyncio.sleep(3)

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