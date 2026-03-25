from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
STATE_FILE = ROOT_DIR / "state.json"
STATE_FILE_EXISTED = STATE_FILE.exists()

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app as backend_app  # noqa: E402


class AdminAuthTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        tmp_root = Path(self.tempdir.name)
        self.frontend_dir = tmp_root / "frontend"
        self.frontend_dir.mkdir()
        (self.frontend_dir / "desk.png").write_bytes(b"fake-image")
        self.agents_file = tmp_root / "agents-state.json"
        self.join_keys_file = tmp_root / "join-keys.json"

        self._orig_frontend_path = backend_app.FRONTEND_PATH
        self._orig_agents_file = backend_app.AGENTS_STATE_FILE
        self._orig_join_keys_file = backend_app.JOIN_KEYS_FILE

        backend_app.FRONTEND_PATH = self.frontend_dir
        backend_app.AGENTS_STATE_FILE = str(self.agents_file)
        backend_app.JOIN_KEYS_FILE = str(self.join_keys_file)

        self.client = backend_app.app.test_client()

    def tearDown(self) -> None:
        backend_app.FRONTEND_PATH = self._orig_frontend_path
        backend_app.AGENTS_STATE_FILE = self._orig_agents_file
        backend_app.JOIN_KEYS_FILE = self._orig_join_keys_file
        self.tempdir.cleanup()

    def _login_asset_editor(self) -> None:
        response = self.client.post("/assets/auth", json={"password": "1234"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

    def test_assets_list_requires_asset_editor_auth(self) -> None:
        response = self.client.get("/assets/list")
        self.assertEqual(response.status_code, 401)

        self._login_asset_editor()

        response = self.client.get("/assets/list")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["path"], "desk.png")

    def test_agent_approve_requires_asset_editor_auth(self) -> None:
        self.agents_file.write_text(
            json.dumps(
                [
                    {"agentId": "star", "isMain": True},
                    {
                        "agentId": "agent_1",
                        "isMain": False,
                        "name": "guest",
                        "authStatus": "pending",
                    },
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        response = self.client.post("/agent-approve", json={"agentId": "agent_1"})
        self.assertEqual(response.status_code, 401)

        self._login_asset_editor()

        response = self.client.post("/agent-approve", json={"agentId": "agent_1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["authStatus"], "approved")

        saved = json.loads(self.agents_file.read_text(encoding="utf-8"))
        target = next(agent for agent in saved if agent.get("agentId") == "agent_1")
        self.assertEqual(target["authStatus"], "approved")
        self.assertIn("authApprovedAt", target)

    def test_agent_reject_requires_asset_editor_auth(self) -> None:
        self.agents_file.write_text(
            json.dumps(
                [
                    {"agentId": "star", "isMain": True},
                    {
                        "agentId": "agent_2",
                        "isMain": False,
                        "name": "guest-2",
                        "joinKey": "ocj_demo",
                        "authStatus": "pending",
                    },
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.join_keys_file.write_text(
            json.dumps(
                {
                    "keys": [
                        {
                            "key": "ocj_demo",
                            "used": True,
                            "usedBy": "guest-2",
                            "usedByAgentId": "agent_2",
                            "usedAt": "2026-03-25T00:00:00",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        response = self.client.post("/agent-reject", json={"agentId": "agent_2"})
        self.assertEqual(response.status_code, 401)

        self._login_asset_editor()

        response = self.client.post("/agent-reject", json={"agentId": "agent_2"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["authStatus"], "rejected")

        saved_agents = json.loads(self.agents_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_agents, [{"agentId": "star", "isMain": True}])

        saved_keys = json.loads(self.join_keys_file.read_text(encoding="utf-8"))
        self.assertFalse(saved_keys["keys"][0]["used"])
        self.assertIsNone(saved_keys["keys"][0]["usedBy"])
        self.assertIsNone(saved_keys["keys"][0]["usedByAgentId"])


def tearDownModule() -> None:
    if not STATE_FILE_EXISTED and STATE_FILE.exists():
        STATE_FILE.unlink()


if __name__ == "__main__":
    unittest.main()
