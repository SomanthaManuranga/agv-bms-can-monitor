"""End-to-end smoke test of the web API with the simulated battery (no hardware)."""
import os
import time

os.environ["AGV_SOURCE"] = "simulate"
os.environ["AGV_PUBLISH_HZ"] = "10"
os.environ["AGV_RECORD_DIR"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_api_end_to_end():
    with TestClient(app) as client:
        deadline = time.time() + 10
        while time.time() < deadline:                  # wait for the first simulated frames
            if client.get("/api/snapshot").json()["values"].get("bms.soc") is not None:
                break
            time.sleep(0.1)

        health = client.get("/api/health")
        assert health.status_code == 200 and health.json()["devices"] == {"bms": True}
        assert health.headers["cache-control"] == "no-cache"
        assert "default-src 'self'" in health.headers["content-security-policy"]

        meta = client.get("/api/meta").json()
        soc = next(s for s in meta["devices"][0]["signals"] if s["key"] == "bms.soc")
        assert soc["label"] == "State of charge" and soc["label_de"] == "Ladezustand"

        snap = client.get("/api/snapshot").json()
        assert snap["type"] == "snapshot" and snap["devices"]["bms"]["online"] is True
        assert snap["values"]["bms.state"] in ("charging", "discharging", "idle", "charger_connected")
        assert snap["values"]["bms.pack_type"] == "12S1P"
        assert snap["stale"] == [] and snap["recorder"] == {"state": "off"}

        events = client.get("/api/events").json()
        assert events["events"][-1]["type"] == "started"

        assert "series" in client.get("/api/history?minutes=5").json()
        assert client.get("/api/history?minutes=0").status_code == 422      # invalid input is rejected

        csv = client.get("/api/export.csv?minutes=5")
        assert csv.status_code == 200 and csv.text.lstrip("\ufeff").startswith("time_utc,unix_time,")
        assert "attachment" in csv.headers["content-disposition"]

        with client.websocket_connect("/ws") as ws:
            first = ws.receive_json()
            assert first["type"] == "snapshot" and "bms.soc" in first["values"]

        page = client.get("/")
        assert page.status_code == 200 and "AGV" in page.text
        assert client.get("/i18n.js").status_code == 200
