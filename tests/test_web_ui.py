"""Integration tests for the FastAPI Web UI endpoints."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import zipfile

from fastapi.testclient import TestClient

import web_ui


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

        zip_res = self.client.get(f"/api/jobs/{job_id}/download")
        self.assertEqual(zip_res.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_res.content)) as zf:
            names = zf.namelist()
            self.assertIn("main.py", names)
            self.assertIn("utils.py", names)
            self.assertIn("README.md", names)


if __name__ == "__main__":
    unittest.main()
