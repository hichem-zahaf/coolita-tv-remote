# Coolita TV Remote

A self-hosted web remote control for **Coolita / Skyworth** smart TVs.
It talks to the TV over the proprietary **Coolink** protocol and exposes a
clean mobile-friendly web UI plus a small REST/WebSocket API, so you can drive
the TV from any device on your network. It works the same whether the PC is
wired and the TV is on Wi-Fi, as long as both are on the same LAN.

![status](https://img.shields.io/badge/status-working-brightgreen)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-lightgrey)

## Features

- Auto-discovers the TV's address and Coolink port: mDNS (`_coolink._tcp.local.`)
  first, then a sweep of the local subnet for the Coolink port
- Works across wired/Wi-Fi segments where multicast is filtered
- D-pad navigation, Home/Back/Menu, volume, media controls
- On-screen keyboard with common Android keycodes
- Voice commands
- Launch / close apps (YouTube, YouTube Kids, Amazon)
- Real-time connection status over WebSocket
- Docker image with host networking for mDNS discovery
- Mobile-friendly, touch-optimized UI

## How it works

```
Browser  <--WebSocket/HTTP-->  FastAPI (this app)  <--WebSocket (Coolink)-->  TV
                                    |
                                    +-- discovery: configured IP -> mDNS -> LAN sweep
```

1. On startup the app looks for the TV: it verifies an explicitly configured
   `TV_IP` (if any), browses for `_coolink._tcp.local.` and decodes the
   `bindPorts` TXT record, then falls back to a TCP sweep of the local subnets
   for the Coolink ports (36233 and 65432).
2. It opens `ws://<TV_IP>:<port>/device/<DEVICE_NAME>/ws` and speaks the
   Coolink protobuf-framed JSON-RPC-ish protocol.
3. The frontend connects to this app over `/ws` and sends key/app/voice
   commands, which are forwarded to the TV.

## Requirements

- Python 3.10+
- A Coolita/Skyworth TV on the same LAN
- Network access to the TV (TCP; mDNS is used when available)

## Quick start

### Run with Python

```bash
git clone https://github.com/hichem-zahaf/coolita-tv-remote.git
cd coolita-tv-remote
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# optional: set TV_IP to pin the address; leave it empty to auto-discover

uvicorn main:app --host 0.0.0.0 --port 8100
```

Open http://localhost:8100 in your browser.

### Run with Docker

```bash
cp .env.example .env
# optional: set TV_IP to pin the address; leave it empty to auto-discover

make start        # build on first run and start in the background
make logs-follow  # optional: watch the logs
make stop         # stop; 'make start' again to resume
```

> Host networking is required for mDNS discovery to work inside the container.

The container uses `restart: unless-stopped`, so once started it comes back
automatically after a reboot (as long as the Docker daemon is enabled at boot).
Run `make autostart` once to make sure it is. Use `make stop` rather than
`make down` when you want it to stay stopped after a reboot.
Run `make help` for the full list of shortcuts.

## Configuration

| Variable     | Default           | Description                                  |
|--------------|-------------------|----------------------------------------------|
| `TV_IP`      | *(empty)*         | Optional IP hint; empty means auto-discover  |
| `DEVICE_NAME`| `Smart_B0B1`      | Coolink device callsign advertised by the TV  |

## API

| Method | Path                 | Description                  |
|--------|----------------------|------------------------------|
| GET    | `/api/status`        | Connection status            |
| POST   | `/api/key/{key_name}`| Press a named key             |
| POST   | `/api/voice`         | Send a voice command         |
| POST   | `/api/app/{app_name}`| Launch an app                |
| POST   | `/api/app/{app_name}/close` | Close an app            |
| WS     | `/ws`                | Real-time control channel    |

Named keys: `home`, `back`, `up`, `down`, `left`, `right`, `ok`, `enter`,
`volume_up`, `volume_down`, `menu`, `media_next`, `media_prev`,
`media_play`, `media_pause`, `settings`. Numeric Android keycodes are also
accepted.

## Project structure

```
.
├── main.py            # FastAPI app, routes, WebSocket
├── coolink.py         # Coolink protocol client
├── static/            # Frontend (HTML/CSS/JS)
├── tests/             # Smoke tests
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Notes & limitations

- The Coolink protocol is reverse-engineered; behaviour may differ between
  firmware versions.
- No authentication is provided — keep this on a trusted LAN.
- mDNS does not always traverse the bridge between a router's wired and
  wireless segments. When it does not, the app falls back to sweeping the
  local subnet for the Coolink port, so a wired PC can still control a TV on
  Wi-Fi on the same LAN.

## License

MIT — see [LICENSE](LICENSE).