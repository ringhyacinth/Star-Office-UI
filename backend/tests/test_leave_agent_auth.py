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


class LeaveAgentAuthTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        tmp_root = Path(self.tempdir.name)
        self.agents_file = tmp_root / "agents-state.json"
        self.join_keys_file = tmp_root / "join-keys.json"

        self._orig_agents_file = backend_app.AGENTS_STATE_FILE
        self._orig_join_keys_file = backend_app.JOIN_KEYS_FILE

        backend_app.AGENTS_STATE_FILE = str(self.agents_file)
        backend_app.JOIN_KEYS_FILE = str(self.join_keys_file)

        self.client = backend_app.app.test_client()
        self._write_fixture_files()

    def tearDown(self) -> None:
        backend_app.AGENTS_STATE_FILE = self._orig_agents_file
        backend_app.JOIN_KEYS_FILE = self._orig_join_keys_file
        self.tempdir.cleanup()

    def _write_fixture_files(self) -> None:
        self.agents_file.write_text(
            json.dumps(
                [
                    {"agentId": "star", "isMain": True},
                    {
                        "agentId": "agent_1",
                        "isMain": False,
                        "name": "guest-1",
                        "joinKey": "ocj_demo",
                        "authStatus": "approved",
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
                            "usedBy": "guest-1",
                            "usedByAgentId": "agent_1",
                            "usedAt": "2026-03-25T00:00:00",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def _login_asset_editor(self) -> None:
        response = self.client.post("/assets/auth", json={"password": "1234"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

    def test_leave_agent_rejects_name_only_without_auth(self) -> None:
        response = self.client.post("/leave-agent", json={"name": "guest-1"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("agentId 和 joinKey", response.get_json()["msg"])

    def test_leave_agent_requires_matching_join_key_for_self_service(self) -> None:
        response = self.client.post(
            "/leave-agent",
            json={"agentId": "agent_1", "joinKey": "wrong-key", "name": "guest-1"},
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            "/leave-agent",
            json={"agentId": "agent_1", "joinKey": "ocj_demo", "name": "guest-1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

        saved_agents = json.loads(self.agents_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_agents, [{"agentId": "star", "isMain": True}])

        saved_keys = json.loads(self.join_keys_file.read_text(encoding="utf-8"))
        self.assertFalse(saved_keys["keys"][0]["used"])
        self.assertIsNone(saved_keys["keys"][0]["usedBy"])

    def test_leave_agent_by_name_still_works_for_owner_session(self) -> None:
        self._login_asset_editor()

        response = self.client.post("/leave-agent", json={"name": "guest-1"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])


def tearDownModule() -> None:
    if not STATE_FILE_EXISTED and STATE_FILE.exists():
        STATE_FILE.unlink()


if __name__ == "__main__":
    unittest.main()
