"""FastAPI backend for Coolita TV web remote."""

import asyncio
import json
import logging
import os
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from coolink import KEY_CODES, CoolinkClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tvremote")

# Optional hint. When empty, the TV is discovered on the local network, which
# is required when both sit behind DHCP.
TV_IP = os.getenv("TV_IP", "").strip()

CALLSIGNS = {
    "youtube": "Cobalt",
    "ytkids": "YTKids",
    "amazon": "Amazon",
}

client = CoolinkClient()
frontend_connections: list[WebSocket] = []


def current_tv_ip() -> str | None:
    """IP of the connected/discovered TV, falling back to the env hint."""
    return client.ip or TV_IP or None


def tv_jsonrpc(method: str, callsign: str) -> dict:
    """Call the TV's HTTP JSON-RPC endpoint (blocking; use to_thread)."""
    ip = current_tv_ip()
    if not ip:
        raise ConnectionError("TV not discovered yet")
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": {"callsign": callsign},
    }
    req = urllib.request.Request(
        f"http://{ip}/jsonrpc",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


async def safe_send(ws: WebSocket, payload: dict):
    try:
        await ws.send_text(json.dumps(payload))
    except Exception:
        pass


async def broadcast_status(connected: bool, port):
    msg = json.dumps(
        {"type": "status", "connected": connected, "port": port, "tv_ip": current_tv_ip()}
    )
    for ws in list(frontend_connections):
        try:
            await ws.send_text(msg)
        except Exception:
            frontend_connections.remove(ws)


@asynccontextmanager
async def lifespan(app: FastAPI):
    client.on_status = lambda c, p: asyncio.ensure_future(broadcast_status(c, p))
    client.run_forever()
    yield
    client.stop()
    await client.disconnect()


app = FastAPI(title="Coolita TV Remote", lifespan=lifespan)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/assets", StaticFiles(directory=str(STATIC_DIR / "assets")), name="assets")


@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))

@app.get("/favicon.ico")
@app.head("/favicon.ico")
@app.get("/favicon.svg")
async def favicon():
    return FileResponse(str(STATIC_DIR / "favicon.svg"), media_type="image/svg+xml")


@app.get("/api/status")
async def status():
    return {"connected": client.connected, "port": client.port, "tv_ip": current_tv_ip()}


@app.post("/api/key/{key_name}")
async def press_key(key_name: str):
    if key_name not in KEY_CODES and not key_name.isdigit():
        return JSONResponse({"error": f"Unknown key: {key_name}"}, status_code=400)
    if key_name in KEY_CODES:
        code = KEY_CODES[key_name]
    elif key_name.isdigit():
        code = int(key_name)
    else:
        return JSONResponse({"error": f"Unknown key: {key_name}"}, status_code=400)
    try:
        result = await client.send_key(code)
        return result
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/voice")
async def voice_command(body: dict):
    text = body.get("text", "")
    if not text:
        return JSONResponse({"error": "Missing text"}, status_code=400)
    try:
        result = await client.send_voice(text)
        return result
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/app/{app_name}")
async def launch_app(app_name: str):
    cs = CALLSIGNS.get(app_name.lower())
    if not cs:
        return JSONResponse({"error": f"Unknown app: {app_name}"}, status_code=400)
    try:
        return await asyncio.to_thread(tv_jsonrpc, "Controller.1.activate", cs)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/app/{app_name}/close")
async def close_app(app_name: str):
    cs = CALLSIGNS.get(app_name.lower())
    if not cs:
        return JSONResponse({"error": f"Unknown app: {app_name}"}, status_code=400)
    try:
        return await asyncio.to_thread(tv_jsonrpc, "Controller.1.deactivate", cs)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    frontend_connections.append(ws)
    # Send current status
    await safe_send(ws, {
        "type": "status",
        "connected": client.connected,
        "port": client.port,
        "tv_ip": current_tv_ip(),
    })
    try:
        while True:
            data = await ws.receive_text()
            msg = json.loads(data)
            if msg.get("type") == "key":
                key = msg.get("key", "")
                code = KEY_CODES.get(key)
                if code is None and key.isdigit():
                    code = int(key)
                if code is not None:
                    try:
                        result = await client.send_key(code)
                        await safe_send(ws, {"type": "result", "key": key, "result": result})
                    except Exception as e:
                        await safe_send(ws, {"type": "error", "message": str(e)})
            elif msg.get("type") == "voice":
                text = msg.get("text", "")
                if text:
                    try:
                        result = await client.send_voice(text)
                        await safe_send(ws, {"type": "result", "voice": text, "result": result})
                    except Exception as e:
                        await safe_send(ws, {"type": "error", "message": str(e)})
            elif msg.get("type") == "app":
                app = msg.get("app", "")
                cs = CALLSIGNS.get(app.lower())
                if cs:
                    try:
                        result = await asyncio.to_thread(
                            tv_jsonrpc, "Controller.1.activate", cs
                        )
                        await safe_send(ws, {"type": "result", "app": app, "result": result})
                    except Exception as e:
                        await safe_send(ws, {"type": "error", "message": str(e)})
    except WebSocketDisconnect:
        pass
    finally:
        if ws in frontend_connections:
            frontend_connections.remove(ws)
