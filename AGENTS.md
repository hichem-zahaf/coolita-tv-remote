# AGENTS.md

## Repo state: two layouts coexist

- Canonical code is `backend/` (FastAPI) plus `frontend/` (React 18 + Vite + Tailwind). The Docker build uses only these.
- Root `main.py`, `coolink.py`, and `static/` are the pre-migration app. They are **not** used by Docker and are out of sync with `backend/`: `backend/coolink.py` has the threaded mDNS fix, `backend/main.py` adds the `/assets` mount.
- `README.md` still documents the old root layout. Trust `Dockerfile`, `pyproject.toml`, and the code over README's structure/quick-start sections.
- Make backend behavior changes in `backend/`; edit root copies only when explicitly working on the legacy app.

## Commands

Setup (from repo root):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt   # backend deps + pytest + ruff
```

Run the backend (create the static dirs once from the repo root, then run from `backend/`):

```bash
mkdir -p backend/static/assets
cd backend && uvicorn main:app --host 0.0.0.0 --port 8100
```

- `backend/main.py` mounts `backend/static` and `backend/static/assets` at import time. Missing dirs abort startup with `RuntimeError: Directory ... does not exist`.
- Do not run `uvicorn backend.main:app` from the repo root: `from coolink import ...` can resolve to the stale root `coolink.py` instead of `backend/coolink.py`.

Frontend:

```bash
cd frontend && npm install && npm run dev   # :5173, proxies /api and /ws to :8100
cd frontend && npm run build                # writes frontend/dist
```

- No lockfile is checked in, and there are no frontend lint/test scripts.
- The built `dist/` is copied into `backend/static` by Docker. Do not commit generated assets or `node_modules/` (`node_modules` is not in `.gitignore`).
- Docker serves the bundle baked into the image. After frontend edits, rerun `docker compose up -d --build`; a plain container restart keeps the old hashed assets. Use the Vite dev server on `:5173` for live reload.

Checks (from repo root):

```bash
ruff check .          # config in pyproject.toml; line length 100, E501 ignored
pytest                # unit tests only; no TV or network needed
pytest tests/test_coolink.py::test_vi_zero   # single test
```

No CI, pre-commit, typecheck, or frontend tests exist.

Docker: `make start` (or `docker compose up -d`). Use `make rebuild` after code edits. Host networking is required for mDNS; UI on `:8100`.

The `Makefile` is the supported entry point: `make help` lists targets, `make stop` stops without removing the container, `make down` removes it, `make logs-follow` tails logs, and `make autostart` enables Docker at boot. The compose file sets `restart: unless-stopped`, so a running container returns after a reboot; `make down` (or `docker compose rm`) breaks that until the next `make start`.

## Wiring and gotchas

- Browser traffic goes to FastAPI's `/ws`; FastAPI talks to the TV through `CoolinkClient` in `backend/coolink.py` using a protobuf-framed WebSocket. The TV is located by `CoolinkClient.discover()`: verify an optional `TV_IP` hint, then mDNS `_coolink._tcp.local.` (`bindPorts` TXT decoded by `decode_bind_ports`), then a TCP sweep of the default-route subnets for ports 36233/65432. The sweep is what makes a wired PC work with a Wi-Fi TV when mDNS multicast is filtered.
- The backend starts fine without a TV and retries discovery/connection in the background.
- App launch/close bypasses Coolink: handlers POST JSON-RPC to `http://<discovered TV IP>/jsonrpc` (`Controller.1.activate` / `deactivate`). The callsign map is shared as `CALLSIGNS` in `backend/main.py`; only `youtube`, `ytkids`, and `amazon` are supported.
- Key names are defined in `KEY_CODES` in `backend/coolink.py`. The frontend duplicates the map plus keyboard shortcuts in `frontend/src/App.jsx`; update both when adding keys.
- `TV_IP` (empty by default; optional pin) and `DEVICE_NAME` (default `Smart_B0B1`) are plain environment variables. The app never loads `.env`; export them, or run `uvicorn main:app --env-file ../.env` from `backend/`. `docker-compose.yml` passes both through (`TV_IP` empty means auto-discovery), and Compose loads a root `.env` automatically, so `.env` overrides the defaults for Docker but not for a direct `uvicorn` run.
- Dependencies are pinned in three files (`pyproject.toml`, `requirements.txt`, `backend/requirements.txt`); Docker installs only `backend/requirements.txt`.
- `pytest` imports the root `coolink.py`, so it does **not** exercise `backend/`. Use `python -m py_compile backend/main.py` or a real run to verify backend edits.

## UI notes

- `PRODUCT.md` is design intent (single phone screen, dark theme, no text input via key codes); the current `App.jsx` is light and multi-column, so treat the doc as direction rather than current state.
- `frontend/tailwind.config.js` replaces Tailwind's `teal` scale with a single color, so `bg-teal-800` / `hover:bg-teal-600` classes in `App.jsx` generate no CSS. Use `teal` / `teal-dim` or the charcoal/stone tokens.
- `frontend/src/styles/index.css` forces `border-radius: 0 !important` globally by design (sharp-corner aesthetic); don't remove it to make one element rounded.
- No authentication is implemented. Keep the app on a trusted LAN.
