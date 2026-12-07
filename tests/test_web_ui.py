"""Integration tests for the FastAPI Web UI endpoints."""

from __future__ import annotations

import base64
import io
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

import web_ui
from browser_client import _normalize_playwright_cookies
from storage import UserProjectStorage


class TestWebUI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(web_ui.app)

    def test_health_and_index(self) -> None:
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Methyl", home.text)
        self.assertIn("Hello, I'm Methyl", home.text)
        self.assertNotIn("vncFrame", home.text)
        self.assertNotIn("logsBox", home.text)
        self.assertNotIn("Restart Server", home.text)
        self.assertNotIn("authModal", home.text)
        self.assertNotIn("Google", home.text)
        self.assertNotIn("Gemini", home.text)

        chats_res = self.client.get("/api/chats", params={"user_id": "test_user"})
        self.assertEqual(chats_res.status_code, 200)
        self.assertEqual(chats_res.json()["user_id"], "test_user")

        node_bin = shutil.which("node")
        if node_bin:
            match = re.search(r"<script>([\s\S]*)</script>", home.text)
            self.assertIsNotNone(match)
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tmp:
                tmp.write(match.group(1))
                js_path = tmp.name
            res = subprocess.run([node_bin, "--check", js_path], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_demo_job_flow_preview_and_zip_download(self) -> None:
        res = self.client.post(
            "/api/jobs",
            json={
                "prompt": "Create a simple demo app",
                "project_name": "ui_demo_test",
                "mode": "demo",
            },
        )
        self.assertEqual(res.status_code, 200)
        job_id = res.json()["job_id"]

        data = {}
        for _ in range(30):
            poll = self.client.get(f"/api/jobs/{job_id}")
            self.assertEqual(poll.status_code, 200)
            data = poll.json()
            if data["status"] in ("completed", "failed"):
                break
            time.sleep(0.1)

        self.assertEqual(data["status"], "completed")
        self.assertIn("stream_text", data)
        self.assertIn("main.py", data["files"])
        self.assertIn("utils.py", data["files"])

        preview = self.client.get(f"/api/jobs/{job_id}/file", params={"path": "main.py"})
        self.assertEqual(preview.status_code, 200)
        self.assertIn("format_banner", preview.json()["content"])

        sse = self.client.get(f"/api/jobs/{job_id}/stream")
        self.assertEqual(sse.status_code, 200)
        self.assertIn('"status": "completed"', sse.text)

        zip_res = self.client.get(f"/api/jobs/{job_id}/download")
        self.assertEqual(zip_res.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_res.content)) as zf:
            names = zf.namelist()
            self.assertIn("main.py", names)
            self.assertIn("utils.py", names)
            self.assertIn("README.md", names)

    def test_attachment_upload_fetch_and_studio_save(self) -> None:
        orig_storage = web_ui.STORAGE
        with tempfile.TemporaryDirectory() as tmp:
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                img_buf = io.BytesIO()
                Image.new("RGB", (64, 64), color=(56, 189, 248)).save(img_buf, format="PNG")
                img_bytes = img_buf.getvalue()

                up = self.client.post(
                    "/api/chats/c_media/upload",
                    data={"user_id": "akash"},
                    files=[
                        ("files", ("avatar.png", img_bytes, "image/png")),
                        ("files", ("notes.txt", b"Important invoice #9942 total 500 USD", "text/plain")),
                    ],
                )
                self.assertEqual(up.status_code, 200)
                atts = up.json()["attachments"]
                self.assertEqual(len(atts), 2)
                self.assertEqual(atts[0]["kind"], "image")
                self.assertEqual(atts[1]["kind"], "document")

                fetched = self.client.get(atts[0]["url"])
                self.assertEqual(fetched.status_code, 200)
                self.assertEqual(fetched.content, img_bytes)

                b64_img = base64.b64encode(img_bytes).decode("ascii")
                saved = self.client.post(
                    "/api/chats/c_media/save-edited-image",
                    json={
                        "user_id": "akash",
                        "filename": "studio_avatar.png",
                        "data_url": f"data:image/png;base64,{b64_img}",
                    },
                )
                self.assertEqual(saved.status_code, 200)
                self.assertEqual(saved.json()["attachment"]["source"], "studio")
            finally:
                web_ui.STORAGE = orig_storage

    def test_auth_endpoints_and_cookie_normalization(self) -> None:
        normalized = _normalize_playwright_cookies(
            [{"name": "__Secure-1PSID", "value": "tok123", "domain": ".google.com", "sameSite": "no_restriction"}]
        )
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0]["sameSite"], "None")

        orig_auth = web_ui.RUNTIME_AUTH_FILE
        with tempfile.TemporaryDirectory() as tmp:
            web_ui.RUNTIME_AUTH_FILE = Path(tmp) / "auth.json"
            try:
                st0 = self.client.get("/api/auth/status").json()
                self.assertIn(st0["mode"], ("guest_auto", "api_fast_lane", "google_session"))

                res_cookies = self.client.post(
                    "/api/auth/cookies",
                    json={"cookies_json": '[{"name":"SID","value":"abc","domain":".google.com"}]'},
                )
                self.assertEqual(res_cookies.status_code, 200)
                self.assertTrue(res_cookies.json()["saved"])

                res_key = self.client.post("/api/auth/api-key", json={"api_key": "AIzaSyTestKey123456"})
                self.assertEqual(res_key.status_code, 200)
                self.assertEqual(res_key.json()["mode"], "api_fast_lane")

                out = self.client.post("/api/auth/logout")
                self.assertEqual(out.status_code, 200)
                self.assertFalse(web_ui.RUNTIME_AUTH_FILE.exists())
            finally:
                web_ui.RUNTIME_AUTH_FILE = orig_auth


if __name__ == "__main__":
    unittest.main()
