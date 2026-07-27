"""Smoke/teste do painel Noctua no Star Office UI (Issue #21).

SOMENTE leitura: valida a derivacao de cor e o endpoint HTTP contra o
status.json produzido pelo NoctuaControlPlane. Nao inicia/para o consumidor.
"""
import importlib.util
import json
import os
import tempfile

import pytest
from datetime import datetime, timezone, timedelta


def _load_app_module():
    import sys
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__)))
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    spec = importlib.util.spec_from_file_location(
        "soi_app", os.path.join(backend_dir, "app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def app_mod():
    return _load_app_module()


def _status_now(seconds_ago=0, **over):
    ts = (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago))
    data = {
        "state": "running",
        "pid": 123,
        "head": "133efba5c5134c66d88aae6b203661f609c2c6c9",
        "started_at": "2026-07-27T00:00:00Z",
        "last_poll_at": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "last_success_at": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "last_error": None,
        "last_ack_task": "t_abc",
    }
    data.update(over)
    return data


def test_color_green_recent(app_mod):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "status.json")
    json.dump(_status_now(5), open(p, "w", encoding="utf-8"))
    out = app_mod._load_noctua_status(p)
    assert out["color"] == "green"


def test_color_yellow_stale(app_mod):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "status.json")
    json.dump(_status_now(45), open(p, "w", encoding="utf-8"))
    out = app_mod._load_noctua_status(p)
    assert out["color"] == "yellow"


def test_color_red_heartbeat_lost(app_mod):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "status.json")
    json.dump(_status_now(120), open(p, "w", encoding="utf-8"))
    out = app_mod._load_noctua_status(p)
    assert out["color"] == "red"
    assert "heartbeat" in out["reason"].lower()


def test_color_red_stopped(app_mod):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "status.json")
    json.dump(_status_now(5, state="stopped"), open(p, "w", encoding="utf-8"))
    out = app_mod._load_noctua_status(p)
    assert out["color"] == "red"


def test_color_red_cycle_error(app_mod):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "status.json")
    json.dump(_status_now(5, last_error="RuntimeError: boom"),
              open(p, "w", encoding="utf-8"))
    out = app_mod._load_noctua_status(p)
    assert out["color"] == "yellow"


def test_color_gray_missing_file(app_mod):
    out = app_mod._load_noctua_status(
        os.path.join(tempfile.mkdtemp(), "nope.json"))
    assert out["color"] == "gray"
    assert out["source"] == "none"


def test_endpoint_reads_live_status(app_mod, tmp_path, monkeypatch):
    p = str(tmp_path / "status.json")
    json.dump(_status_now(5), open(p, "w", encoding="utf-8"))
    monkeypatch.setenv("NOCTUA_AUDIT_STATUS_PATH", p)
    client = app_mod.app.test_client()
    r = client.get("/api/noctua-audit-status")
    assert r.status_code == 200
    body = r.get_json()
    assert body["color"] == "green"
    assert body["source"] == "live"
    assert body["head"].startswith("133efba")
