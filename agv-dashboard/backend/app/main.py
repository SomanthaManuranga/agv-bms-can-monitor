"""FastAPI application: CAN acquisition in the background, REST + WebSocket API,
and the dashboard (static files) on the same port.

Start (from the backend folder):   python -m app
"""
import asyncio
import contextlib
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import load_settings
from .devices import load_devices
from .recorder import Recorder
from .sources import make_source
from .store import VERSION, Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("agv")

settings = load_settings()
store = Store(load_devices(), settings)
source = make_source(settings)
recorder = (Recorder(settings.record_dir, settings.can_channel, settings.record_keep_days,
                     settings.record_min_free_mb)
            if settings.record_dir and settings.source == "socketcan" else None)
clients: set[WebSocket] = set()


def _recorder_status() -> dict:
    return recorder.status if recorder else {"state": "off"}


def _snapshot_text() -> str:
    return json.dumps(store.snapshot(time.time(), source.status, _recorder_status()), separators=(",", ":"))


async def acquisition_loop() -> None:
    """Read frames forever. Whatever goes wrong, log it and start again."""
    while True:
        try:
            async for frame in source.frames():
                store.ingest(frame)
                if recorder:
                    recorder.write(frame)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("acquisition stopped unexpectedly - restarting in 2 s")
            source.status = {"mode": source.status.get("mode", "?"), "state": "error",
                             "detail": "internal error, restarting"}
        await asyncio.sleep(2.0)


async def _send(ws: WebSocket, text: str) -> None:
    try:
        await asyncio.wait_for(ws.send_text(text), timeout=2.0)
    except Exception:
        clients.discard(ws)
        with contextlib.suppress(Exception):
            await ws.close()


async def publish_loop() -> None:
    """Refresh values / alarms / history and push a snapshot to every browser."""
    period = 1.0 / settings.publish_hz
    while True:
        try:
            now = time.time()
            sample = store.tick(now, source.status, _recorder_status())
            if clients:
                message = store.snapshot(now, source.status, _recorder_status())
                if sample:
                    message["sample"] = sample
                text = json.dumps(message, separators=(",", ":"))
                await asyncio.gather(*(_send(ws, text) for ws in list(clients)))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("publish loop error")
        await asyncio.sleep(period)


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("AGV Monitor %s | source=%s channel=%s replay=%s record=%s", VERSION, settings.source,
             settings.can_channel, settings.replay_file or "-", settings.record_dir or "off")
    tasks = [asyncio.create_task(acquisition_loop()), asyncio.create_task(publish_loop())]
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    if recorder:
        recorder.close()


app = FastAPI(title="AGV Monitor", version=VERSION, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2000)


@app.middleware("http")
async def response_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"            # dashboard updates show up at once
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self' ws: wss:; frame-ancestors 'self'")
    return response


@app.get("/api/health")
def health():
    return {"status": "ok", "version": VERSION, "source": source.status, "recorder": _recorder_status(),
            "frames_total": store.frames_total, "clients": len(clients),
            "devices": {d.id: store.online(d.id) for d in store.devices}}


@app.get("/api/meta")
def meta():
    return store.meta_payload()


@app.get("/api/snapshot")
def snapshot():
    return store.snapshot(time.time(), source.status, _recorder_status())


@app.get("/api/events")
def events(limit: int = Query(50, ge=1, le=200)):
    return store.events_payload(limit)


@app.get("/api/history")
def history(minutes: float = Query(15, gt=0, le=24 * 60)):
    return JSONResponse(store.history_payload(minutes))


@app.get("/api/export.csv")
def export_csv(minutes: float = Query(60, gt=0, le=24 * 60)):
    name = time.strftime("agv_bms_%Y-%m-%d_%H%M%S.csv")
    # The byte order mark makes Excel read the file as UTF-8 (needed for "°C").
    return Response("\ufeff" + store.export_csv(minutes), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    await ws.accept()
    if len(clients) >= settings.max_clients:
        await ws.close(code=1013, reason="too many clients")
        return
    try:
        await ws.send_text(_snapshot_text())
        clients.add(ws)
        while True:  # the dashboard sends nothing; this only waits for the disconnect
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        clients.discard(ws)


if Path(settings.frontend_dir).is_dir():
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="dashboard")
else:
    log.warning("frontend folder not found: %s", settings.frontend_dir)
