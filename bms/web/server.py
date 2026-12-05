#!/usr/bin/env python3
"""
server.py - web server for the AGV BMS dashboard (MDA Topic 1, Team AGV-AVBD1)

It does NOT change the backend. It starts the existing backend exactly like
you do by hand:
        python3 bms_live.py --json
reads the JSON line it prints every second (the team data contract), and gives
that line to every browser that has the dashboard open.

    BMS -> CAN -> bms_live.py --json  --(1 JSON line / s)-->  server.py  -->  browsers
                  (unchanged backend)                          (this file)

Only the Python standard library is used - nothing to install.

Run on the Raspberry Pi (in ~/bms):
    venv/bin/python web/server.py                  # live data from can0
    venv/bin/python web/server.py --channel vcan0  # other CAN channel

Run on a laptop without the AGV (replays a recorded decoded.jsonl):
    python web/server.py --replay path/to/decoded.jsonl

Then open  http://<address>:8080

The server is read-only: it never sends anything to the CAN bus.
"""
import argparse
import collections
import csv
import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
BMS_DIR = os.path.dirname(HERE)                 # the folder with bms_live.py
STATIC_DIR = os.path.join(HERE, "static")
BACKEND = os.path.join(BMS_DIR, "bms_live.py")
DATA_DIR = os.path.join(BMS_DIR, "data")

HISTORY_SECONDS = 3600      # the backend sends 1 line per second -> 1 hour of history
MAX_CLIENTS = 30
RESTART_DELAY_S = 3.0
VERSION = "1.0"

# Values offered as trend history (name -> how to read it from one contract line)
HISTORY_FIELDS = {
    "soc": lambda c: c.get("soc_pct"),
    "pack_voltage": lambda c: c.get("pack_voltage_v"),
    "current": lambda c: c.get("current_a"),
    "power": lambda c: c.get("power_w"),
    "remaining_ah": lambda c: c.get("remaining_capacity_ah"),
    "temp_pack": lambda c: _item(c.get("temp_c"), 0),
    "temp_ambient": lambda c: _item(c.get("temp_c"), 1),
    "cell_min": lambda c: min(c["cell_v"]) if c.get("cell_v") else None,
    "cell_max": lambda c: max(c["cell_v"]) if c.get("cell_v") else None,
    "cell_mismatch_mv": lambda c: c.get("cell_mismatch_mv"),
}


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _item(values, index):
    return values[index] if isinstance(values, list) and len(values) > index else None


CHILD = {"proc": None}      # the running bms_live.py process (stopped when the server stops)


class Hub:
    """Keeps the latest line, one hour of history, and the connected browsers."""

    def __init__(self, mode, detail):
        self.lock = threading.Lock()
        self.latest = None
        self.latest_mono = None
        self.history = collections.deque(maxlen=HISTORY_SECONDS)   # (unix time, contract line)
        self.clients = set()
        self.lines_total = 0
        self.bad_lines = 0
        self.started = time.time()
        self.backend = {"mode": mode, "state": "starting", "detail": detail, "restarts": 0}

    def set_backend(self, state, detail=None, restarted=False):
        with self.lock:
            self.backend["state"] = state
            if detail is not None:
                self.backend["detail"] = detail
            if restarted:
                self.backend["restarts"] += 1

    def publish(self, contract):
        now = time.time()
        with self.lock:
            self.latest, self.latest_mono = contract, time.monotonic()
            self.history.append((round(now, 3), contract))
            self.lines_total += 1
            clients = list(self.clients)
        message = self.message(now)
        for q in clients:
            try:
                q.put_nowait(message)
            except queue.Full:              # browser too slow -> drop it, it will reconnect
                self.remove(q)

    def add(self, q):
        with self.lock:
            if len(self.clients) >= MAX_CLIENTS:
                return False
            self.clients.add(q)
            return True

    def remove(self, q):
        with self.lock:
            self.clients.discard(q)

    @staticmethod
    def recording():
        """Is `bms.sh record` running? (read-only look at the files bms.sh writes)"""
        try:
            if os.path.isfile(os.path.join(DATA_DIR, ".pids")):
                with open(os.path.join(DATA_DIR, ".current"), encoding="utf-8") as fh:
                    return {"active": True, "folder": os.path.basename(fh.read().strip())}
        except OSError:
            pass
        return {"active": False, "folder": ""}

    def status(self):
        with self.lock:
            age = None if self.latest_mono is None else round(time.monotonic() - self.latest_mono, 1)
            return {
                "version": VERSION,
                "backend": dict(self.backend),
                "lines_total": self.lines_total,
                "bad_lines": self.bad_lines,
                "last_line_age_s": age,
                "clients": len(self.clients),
                "uptime_s": int(time.time() - self.started),
                "recording": self.recording(),
            }

    def message(self, now=None):
        """What a browser receives: the untouched contract line + server status."""
        return json.dumps({"type": "data", "t": round(now or time.time(), 3),
                           "data": self.latest, "server": self.status()}, separators=(",", ":"))

    def history_rows(self, minutes):
        with self.lock:
            items = list(self.history)[-max(1, int(minutes * 60)):]
        keys = list(HISTORY_FIELDS)
        rows = []
        for t, c in items:
            online = c.get("bms_online", True)
            row = [t]
            for key in keys:
                try:
                    row.append(_number(HISTORY_FIELDS[key](c)) if online else None)
                except Exception:
                    row.append(None)
            rows.append(row)
        return {"keys": keys, "rows": rows}

    def export_csv(self, minutes):
        """All values of the last minutes as CSV (lists become cell_1, cell_2, ...)."""
        with self.lock:
            items = list(self.history)[-max(1, int(minutes * 60)):]
        flat_rows, columns = [], ["time_utc"]
        for t, c in items:
            flat = {"time_utc": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            for key, value in c.items():
                if key == "ts":
                    continue
                if isinstance(value, list):
                    names = {"cell_v": "cell_{}_v", "temp_c": "temp_{}_c"}.get(key, key + "_{}")
                    if key == "status":
                        flat["status"] = " ".join(str(v) for v in value)
                    else:
                        for i, v in enumerate(value, start=1):
                            flat[names.format(i)] = v
                else:
                    flat[key] = value
            for key in flat:
                if key not in columns:
                    columns.append(key)
            flat_rows.append(flat)
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=columns, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(flat_rows)
        return out.getvalue()


# --------------------------------------------------------------------- sources
def run_backend(hub, channel):
    """Start `bms_live.py --json`, read its lines; if it stops, start it again."""
    cmd = [sys.executable, "-u", BACKEND, "--json", "--channel", channel]
    first = True
    while True:
        errors = collections.deque(maxlen=5)
        try:
            proc = subprocess.Popen(cmd, cwd=BMS_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as err:
            hub.set_backend("stopped", f"cannot start bms_live.py: {err}")
            time.sleep(RESTART_DELAY_S)
            continue
        CHILD["proc"] = proc
        hub.set_backend("running", f"bms_live.py --json ({channel})", restarted=not first)
        first = False
        threading.Thread(target=lambda p=proc: errors.extend(l.strip() for l in p.stderr if l.strip()),
                         daemon=True).start()
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                contract = json.loads(line)
                if not isinstance(contract, dict):
                    raise ValueError("not a JSON object")
            except ValueError:
                hub.bad_lines += 1
                continue
            hub.publish(contract)
        code = proc.wait()
        time.sleep(0.2)                      # let the error reader finish
        reason = errors[-1] if errors else f"exit code {code}"
        hub.set_backend("stopped", f"bms_live.py stopped: {reason}")
        print(f"[server] backend stopped ({reason}) - restarting in {RESTART_DELAY_S:.0f} s", flush=True)
        time.sleep(RESTART_DELAY_S)


def run_replay(hub, path, speed):
    """Replay a recorded decoded.jsonl forever (for tests without the AGV)."""
    with open(path, encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip().startswith("{")]
    if not lines:
        hub.set_backend("stopped", f"no data in {os.path.basename(path)}")
        return
    hub.set_backend("replay", os.path.basename(path))
    while True:
        for contract in lines:
            contract = dict(contract)
            contract["ts"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            hub.publish(contract)
            time.sleep(1.0 / speed)


# ------------------------------------------------------------------ web server
class Handler(SimpleHTTPRequestHandler):
    hub = None      # set in main()
    server_version = "AGV-BMS-Web/" + VERSION

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=STATIC_DIR, **kwargs)

    def log_message(self, fmt, *args):       # keep the console quiet
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'self'")
        super().end_headers()

    def _send(self, body, content_type, status=200, extra=None):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, status=200):
        self._send(json.dumps(obj, separators=(",", ":")), "application/json", status)

    def _minutes(self, query, default):
        try:
            return min(max(float(query.get("minutes", [default])[0]), 0.1), HISTORY_SECONDS / 60)
        except ValueError:
            return default

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        hub = self.hub
        if url.path == "/api/stream":
            return self._stream()
        if url.path == "/api/latest":
            return self._json({"t": round(time.time(), 3), "data": hub.latest, "server": hub.status()})
        if url.path == "/api/history":
            return self._json(hub.history_rows(self._minutes(query, 60)))
        if url.path == "/api/health":
            return self._json({"status": "ok", **hub.status()})
        if url.path == "/api/export.csv":
            name = time.strftime("agv_bms_%Y-%m-%d_%H%M%S.csv")
            # The byte order mark makes Excel read the file as UTF-8.
            return self._send("﻿" + hub.export_csv(self._minutes(query, 60)), "text/csv; charset=utf-8",
                              extra={"Content-Disposition": f'attachment; filename="{name}"'})
        if url.path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        return super().do_GET()               # dashboard files from web/static

    def _stream(self):
        """Server-Sent Events: one message per backend line, a status message when quiet."""
        hub = self.hub
        q = queue.Queue(maxsize=20)
        if not hub.add(q):
            return self._json({"error": "too many clients"}, 503)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(f"retry: 2000\ndata: {hub.message()}\n\n".encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    message = q.get(timeout=2.0)
                except queue.Empty:           # backend silent -> still tell the browser our status
                    message = hub.message()
                self.wfile.write(f"data: {message}\n\n".encode("utf-8"))
                self.wfile.flush()
                with hub.lock:
                    if q not in hub.clients:  # dropped as too slow
                        return
        except (BrokenPipeError, ConnectionError, OSError):
            pass
        finally:
            hub.remove(q)


def main():
    ap = argparse.ArgumentParser(description="Web server for the AGV BMS dashboard")
    ap.add_argument("--channel", default="can0", help="CAN channel given to bms_live.py (default can0)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = reachable from other devices")
    ap.add_argument("--replay", metavar="FILE", help="replay a recorded decoded.jsonl instead of live data")
    ap.add_argument("--speed", type=float, default=1.0, help="replay speed (lines per second)")
    a = ap.parse_args()

    if a.replay:
        hub = Hub("replay", os.path.basename(a.replay))
        worker = threading.Thread(target=run_replay, args=(hub, a.replay, max(a.speed, 0.1)), daemon=True)
    else:
        hub = Hub("live", f"bms_live.py --json ({a.channel})")
        worker = threading.Thread(target=run_backend, args=(hub, a.channel), daemon=True)
    worker.start()

    Handler.hub = hub
    ThreadingHTTPServer.daemon_threads = True
    httpd = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"[server] AGV BMS dashboard on http://{a.host}:{a.port}   (mode: {hub.backend['mode']})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        proc = CHILD["proc"]
        if proc is not None and proc.poll() is None:   # stop the backend we started
            proc.terminate()


if __name__ == "__main__":
    main()
