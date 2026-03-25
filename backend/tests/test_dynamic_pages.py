from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
STATE_FILE = ROOT_DIR / "state.json"
STATE_FILE_EXISTED = STATE_FILE.exists()

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app as backend_app  # noqa: E402


class DynamicPagesTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.client = backend_app.app.test_client()

    def test_join_page_uses_runtime_invite_url_and_office_name(self) -> None:
        with patch.object(backend_app, "get_office_name_from_identity", return_value="测试办公室"):
            response = self.client.get("/join")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("测试办公室", html)
        self.assertIn("http://localhost/invite", html)
        self.assertNotIn("office.example.com", html)

    def test_invite_page_uses_runtime_join_url_and_office_name(self) -> None:
        with patch.object(backend_app, "get_office_name_from_identity", return_value="测试办公室"):
            response = self.client.get("/invite")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("测试办公室", html)
        self.assertIn("http://localhost/join", html)
        self.assertNotIn("office.example.com", html)


def tearDownModule() -> None:
    if not STATE_FILE_EXISTED and STATE_FILE.exists():
        STATE_FILE.unlink()


if __name__ == "__main__":
    unittest.main()
