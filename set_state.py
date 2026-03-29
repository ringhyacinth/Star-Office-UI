#!/usr/bin/env python3
"""Update Star Office UI state (for testing or agent-driven sync).

For automatic state sync from OpenClaw: add a rule in your agent SOUL.md or AGENTS.md:
  Before starting a task: run `python3 set_state.py writing "doing XYZ"`.
  After finishing: run `python3 set_state.py idle "ready"`.
The office UI reads state from the same state.json this script writes.
"""

import json
import os
import sys
from datetime import datetime

STATE_FILE = os.environ.get(
    "STAR_OFFICE_STATE_FILE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json"),
)

VALID_STATES = [
    "idle",
    "writing",
    "receiving",
    "replying",
    "researching",
    "executing",
    "syncing",
    "error"
]

# Canonical state → area mapping (keep in sync with backend STATE_TO_AREA_MAP)
STATE_AREA_MAP = {
    "idle": "breakroom",
    "error": "error",
}
DEFAULT_WORK_AREA = "writing"


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "state": "idle",
        "detail": "待命中...",
        "progress": 0,
        "updated_at": datetime.now().isoformat()
    }

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    _sync_main_agent(state)


def _sync_main_agent(state):
    """Sync main agent state to agents-state.json so multi-agent view reflects updates."""
    agents_file = os.path.join(os.path.dirname(STATE_FILE), "agents-state.json")
    try:
        if not os.path.exists(agents_file):
            return
        with open(agents_file, "r", encoding="utf-8") as f:
            agents = json.load(f)
        main = next((a for a in agents if a.get("isMain")), None)
        if not main:
            return
        s = state.get("state", "idle")
        main["state"] = s
        main["detail"] = state.get("detail", "")
        main["updated_at"] = state.get("updated_at", datetime.now().isoformat())
        main["area"] = STATE_AREA_MAP.get(s, DEFAULT_WORK_AREA)
        with open(agents_file, "w", encoding="utf-8") as f:
            json.dump(agents, f, ensure_ascii=False, indent=2)
    except Exception:
        pass  # Best-effort sync; non-fatal

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python set_state.py <state> [detail]")
        print(f"状态选项: {', '.join(VALID_STATES)}")
        print("\n例子:")
        print("  python set_state.py idle")
        print("  python set_state.py researching \"在查 Godot MCP...\"")
        print("  python set_state.py writing \"在写热点日报模板...\"")
        sys.exit(1)
    
    state_name = sys.argv[1]
    detail = sys.argv[2] if len(sys.argv) > 2 else ""
    
    if state_name not in VALID_STATES:
        print(f"无效状态: {state_name}")
        print(f"有效选项: {', '.join(VALID_STATES)}")
        sys.exit(1)
    
    state = load_state()
    state["state"] = state_name
    state["detail"] = detail
    state["updated_at"] = datetime.now().isoformat()
    
    save_state(state)
    print(f"状态已更新: {state_name} - {detail}")
