"""Smoke do painel Noctua no Star Office UI (Issue #21) — sem pytest.

Usa o venv do Star Office UI (Flask presente). Valida a derivacao de cor
e o endpoint HTTP contra status.json. Nao inicia/para o consumidor.
"""
import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("soi_app", os.path.join(HERE, "app.py"))
app_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_mod)


def status_now(seconds_ago=0, **over):
    ts = (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago))
    s = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    data = {
        "state": "running", "pid": 123,
        "head": "133efba5c5134c66d88aae6b203661f609c2c6c9",
        "started_at": "2026-07-27T00:00:00Z",
        "last_poll_at": s, "last_success_at": s,
        "last_error": None, "last_ack_task": "t_abc",
    }
    data.update(over)
    return data


def write_tmp(data):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "status.json")
    json.dump(data, open(p, "w", encoding="utf-8"))
    return p


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)


# Cores
p = write_tmp(status_now(5))
check("verde recente", app_mod._load_noctua_status(p)["color"] == "green")
p = write_tmp(status_now(45))
check("amarelo atrasado 45s", app_mod._load_noctua_status(p)["color"] == "yellow")
p = write_tmp(status_now(120))
check("vermelho heartbeat perdido", app_mod._load_noctua_status(p)["color"] == "red")
p = write_tmp(status_now(5, state="stopped"))
check("vermelho stopped", app_mod._load_noctua_status(p)["color"] == "red")
p = write_tmp(status_now(5, last_error="RuntimeError: boom"))
check("amarelo erro de ciclo", app_mod._load_noctua_status(p)["color"] == "yellow")
check("cinza arquivo ausente",
      app_mod._load_noctua_status(os.path.join(tempfile.mkdtemp(), "x.json"))["color"] == "gray")

# Endpoint HTTP (test client) apontando para o status.json real do consumidor
real = "C:/tmp/audit_run/status.json"
os.environ["NOCTUA_AUDIT_STATUS_PATH"] = real
if os.path.exists(real):
    client = app_mod.app.test_client()
    r = client.get("/api/noctua-audit-status")
    check("endpoint HTTP 200", r.status_code == 200)
    body = r.get_json()
    check("endpoint source=live", body.get("source") == "live")
    check("endpoint tem color valido",
          body.get("color") in ("green", "yellow", "red", "gray"))
    print("  -> cor atual:", body.get("color"), "| head:",
          (body.get("head") or "")[:8], "| last_ack:",
          body.get("last_ack_task"))
else:
    print("WARN: status.json real ausente (consumidor nao roda?)")

print("ALL OK")
