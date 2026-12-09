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
from unittest import mock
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
        self.assertNotIn("syncModal", home.text)
        self.assertNotIn("github_pat_", home.text)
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

    def test_github_sync_endpoints_and_hash_dedup(self) -> None:
        from github_sync import GitHubRepoSync

        orig_sync = web_ui.GITHUB_SYNC
        orig_auth = web_ui.RUNTIME_AUTH_FILE
        orig_storage = web_ui.STORAGE
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            web_ui.RUNTIME_AUTH_FILE = tdir / "auth.json"
            web_ui.STORAGE = UserProjectStorage(root=tdir / "user_data")
            web_ui.STORAGE.save_code_files("akash", "c1", [("app.py", "print('ok')\n")])
            web_ui.GITHUB_SYNC = GitHubRepoSync(token="", repo="aakash7911/opera_Methyl_0.01")
            try:
                st = self.client.get("/api/sync/status").json()
                self.assertFalse(st["enabled"])

                with mock.patch.object(GitHubRepoSync, "verify_connection", return_value={"ok": True, "repo": "aakash7911/opera_Methyl_0.01", "push": True}), \
                     mock.patch.object(GitHubRepoSync, "_upsert_file", return_value=True) as upsert_mock:
                    cfg_res = self.client.post(
                        "/api/sync/config",
                        json={"token": "ghp_testtoken123456", "repo": "aakash7911/opera_Methyl_0.01", "user_id": "akash"},
                    )
                    self.assertEqual(cfg_res.status_code, 200)
                    self.assertTrue(cfg_res.json()["saved"])
                    self.assertEqual(cfg_res.json()["synced_chats"], 1)
                    self.assertGreaterEqual(upsert_mock.call_count, 2)  # chat.json + files/app.py

                    now_res = self.client.post("/api/sync/now", params={"user_id": "akash"})
                    self.assertEqual(now_res.status_code, 200)
                    self.assertEqual(now_res.json()["synced_chats"], 1)
            finally:
                web_ui.GITHUB_SYNC = orig_sync
                web_ui.RUNTIME_AUTH_FILE = orig_auth
                web_ui.STORAGE = orig_storage

    def test_browser_worker_recovers_from_new_chat_target_crash(self) -> None:
        from types import SimpleNamespace
        from browser_worker import BrowserWorker

        worker = BrowserWorker()

        class CrashedClient:
            def __init__(self) -> None:
                self.config = web_ui.WorkflowConfig(headless=False)
                self.log_fn = None
                self.on_stream_fn = None
                self.page = SimpleNamespace(url="https://gemini.google.com/app/old")
                self._context = None
                self.closed = False

            def new_chat(self) -> None:
                raise RuntimeError("Locator.click: Target crashed")

            def close(self) -> None:
                self.closed = True

            def current_ram_mb(self):
                return 310.0

        class HealthyClient(CrashedClient):
            def connect(self) -> None:
                return None

            def ensure_ready(self) -> None:
                return None

            def new_chat(self) -> None:
                return None

            def ask(self, prompt: str) -> str:
                return "Sab set hai bhai! 😂✨"

        crashed = CrashedClient()
        worker._client = crashed  # type: ignore[assignment]
        worker._turns_in_browser = 6

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            with mock.patch("browser_worker.GeminiBrowserClient", return_value=HealthyClient()):
                reply, _ = worker.run_chat_turn(
                    user_id="akash",
                    chat_id="crash_test",
                    user_message="Hi!",
                    storage=storage,
                    github_sync=None,
                    log_fn=lambda _m: None,
                )
        self.assertTrue(crashed.closed)
        self.assertIn("Sab set hai", reply)

    def test_headless_browser_clears_memory_stateless_after_turn(self) -> None:
        from types import SimpleNamespace
        from browser_worker import BrowserWorker

        worker = BrowserWorker()
        calls = {"free": 0, "close": 0}

        class StatelessClient:
            def __init__(self) -> None:
                self.config = web_ui.WorkflowConfig(headless=True)
                self.log_fn = None
                self.on_stream_fn = None
                self.page = SimpleNamespace(url="https://gemini.google.com/app")
                self._context = None

            def ensure_ready(self) -> None:
                return None

            def ask(self, prompt: str) -> str:
                return "Sab set hai, GitHub memory se yaad hai!"

            def free_page_memory(self) -> None:
                calls["free"] += 1

            def current_ram_mb(self):
                return 310.0

            def close(self) -> None:
                calls["close"] += 1

        worker._client = StatelessClient()  # type: ignore[assignment]
        worker._turns_in_browser = 0

        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            reply, _ = worker.run_chat_turn(
                user_id="akash",
                chat_id="stateless_chat",
                user_message="kahan chal rahe the?",
                storage=storage,
                github_sync=None,
                log_fn=lambda _m: None,
            )

        self.assertIn("GitHub memory", reply)
        self.assertEqual(calls["free"], 1)
        self.assertEqual(calls["close"], 0)
        self.assertEqual(worker._turns_in_browser, 0)

    def test_wait_for_response_breaks_zero_char_streaming_hang(self) -> None:
        from browser_client import GeminiBrowserClient, GeminiRateLimitError
        from config import WorkflowConfig

        client = GeminiBrowserClient(config=WorkflowConfig(poll_interval_sec=0.01, response_timeout_sec=120.0))
        client._poll_response_state = lambda: (1, True, "")  # type: ignore[method-assign]
        client._save_debug_screenshot = lambda: None  # type: ignore[method-assign]
        client._mem_label = lambda: "ram=405MB"  # type: ignore[method-assign]
        client._page = type("FakePage", (), {"url": "https://gemini.google.com/app", "is_closed": lambda self: False})()  # type: ignore[assignment]

        for before in (0, 1):
            ticks = iter([0.0, 0.1, 0.2, 6.0, 33.0, 34.0])
            with mock.patch("browser_client.time.monotonic", side_effect=lambda: next(ticks, 34.0)):
                with self.assertRaises(GeminiRateLimitError):
                    client._wait_for_response(before_count=before)

        # Renderer crash inside _poll_response_state must raise immediately, not hang for 45s
        def crashed_eval(*args, **kwargs):
            raise RuntimeError("Page.evaluate: Target crashed")

        client._page = type("CrashPage", (), {"evaluate": crashed_eval, "url": "https://gemini.google.com/app", "is_closed": lambda self: False})()  # type: ignore[assignment]
        crash_client = GeminiBrowserClient(config=WorkflowConfig())
        crash_client._page = client._page
        with self.assertRaises(Exception) as ctx:
            crash_client._poll_response_state()
        self.assertIn("Target crashed", str(ctx.exception))

    def test_browser_worker_keeps_open_browser_alive_during_soft_retry(self) -> None:
        from types import SimpleNamespace
        from browser_client import GeminiRateLimitError
        from browser_worker import BrowserWorker

        worker = BrowserWorker()
        page_obj = SimpleNamespace(
            url="https://gemini.google.com/app",
            goto=lambda url, **kw: None,
        )
        attempts = {"count": 0}
        close_calls = {"count": 0}

        class FlakyOnceClient:
            def __init__(self) -> None:
                self.config = web_ui.WorkflowConfig(headless=True)
                self.log_fn = None
                self.on_stream_fn = None
                self.page = page_obj
                self._context = None

            def ensure_ready(self) -> None:
                return None

            def new_chat(self) -> None:
                return None

            def free_page_memory(self) -> None:
                return None

            def ask(self, prompt: str) -> str:
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise GeminiRateLimitError("temporary stall")
                return "Retry par turant aa gaya!"

            def current_ram_mb(self):
                return 310.0

            def close(self) -> None:
                close_calls["count"] += 1

        worker._client = FlakyOnceClient()  # type: ignore[assignment]
        worker._turns_in_browser = 0
        with tempfile.TemporaryDirectory() as tmp:
            storage = UserProjectStorage(root=Path(tmp))
            reply, _ = worker.run_chat_turn(
                user_id="akash",
                chat_id="retry_keep_alive",
                user_message="kese ho?",
                storage=storage,
                github_sync=None,
                log_fn=lambda _m: None,
            )
        self.assertIn("Retry par turant", reply)
        self.assertEqual(attempts["count"], 2)
        self.assertEqual(close_calls["count"], 0)
        self.assertIsNotNone(worker._client)

    def test_qr_account_auto_create_download_and_qr_recovery_across_users(self) -> None:
        import io
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            orig_storage = web_ui.STORAGE
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                client = TestClient(web_ui.app)

                # 1) Two first-time users auto-get separate unique accounts + JWT + QR
                s1 = client.post("/api/account/session", json={})
                self.assertEqual(s1.status_code, 200)
                u1 = s1.json()
                self.assertTrue(u1["is_new"])
                self.assertTrue(u1["user_id"].startswith("u_"))
                self.assertTrue(u1["token"])

                s2 = client.post("/api/account/session", json={})
                self.assertEqual(s2.status_code, 200)
                u2 = s2.json()
                self.assertNotEqual(u1["user_id"], u2["user_id"])

                # 2) Returning user with saved JWT gets is_new=False & isolated chat library
                s1_again = client.post("/api/account/session", json={"token": u1["token"]})
                self.assertEqual(s1_again.status_code, 200)
                self.assertFalse(s1_again.json()["is_new"])
                self.assertEqual(s1_again.json()["user_id"], u1["user_id"])

                chat_a = web_ui.STORAGE.create_chat(u1["user_id"], title="User 1 Secret")["chat_id"]
                web_ui.STORAGE.append_message(u1["user_id"], chat_a, role="user", content="Meri purani chat")
                web_ui.STORAGE.create_chat(u2["user_id"], title="User 2 Chat")

                c1 = client.get(f"/api/chats?user_id={u1['user_id']}").json()["chats"]
                c2 = client.get(f"/api/chats?user_id={u2['user_id']}").json()["chats"]
                self.assertEqual(len(c1), 1)
                self.assertEqual(c1[0]["title"], "User 1 Secret")
                self.assertEqual(len(c2), 1)
                self.assertEqual(c2[0]["title"], "User 2 Chat")

                # 3) Always-available colorful QR download endpoint returns vibrant PNG card with embedded user_id
                qr_resp = client.get(f"/api/account/qr?token={u1['token']}&download=1")
                self.assertEqual(qr_resp.status_code, 200)
                self.assertEqual(qr_resp.headers["content-type"], "image/png")
                self.assertIn(f"methyl_account_{u1['user_id']}.png", qr_resp.headers.get("content-disposition", ""))
                with Image.open(io.BytesIO(qr_resp.content)) as qr_img:
                    self.assertEqual(qr_img.size, (540, 650))
                    self.assertIn("methyl_qr", qr_img.info)
                    self.assertEqual(qr_img.info.get("methyl_user_id"), u1["user_id"])

                # 4) Clear local JWT / switch device -> upload QR image restores chats + issues fresh JWT
                login_resp = client.post(
                    "/api/account/qr/login",
                    files={"file": (f"methyl_account_{u1['user_id']}.png", qr_resp.content, "image/png")},
                )
                self.assertEqual(login_resp.status_code, 200)
                login_data = login_resp.json()
                self.assertTrue(login_data["ok"])
                self.assertEqual(login_data["user_id"], u1["user_id"])
                self.assertTrue(login_data["token"])
                self.assertEqual(len(login_data["chats"]), 1)
                self.assertEqual(login_data["chats"][0]["title"], "User 1 Secret")

                # 5) Forged/invalid image fails cleanly
                bad_buf = io.BytesIO()
                Image.new("RGB", (60, 60), (255, 255, 255)).save(bad_buf, format="PNG")
                bad_resp = client.post(
                    "/api/account/qr/login",
                    files={"file": ("not_a_qr.png", bad_buf.getvalue(), "image/png")},
                )
                self.assertEqual(bad_resp.status_code, 400)

                # 6) HTML UI renders Account Modal controls
                page_html = client.get("/").text
                self.assertIn("My QR Account", page_html)
                self.assertIn("Download QR Pass", page_html)
                self.assertIn("Upload QR to Restore", page_html)
            finally:
                web_ui.STORAGE = orig_storage

    def test_phone_voice_command_planner_safety_and_queue_bridge(self) -> None:
        from phone_agent import build_phone_control_prompt, parse_llm_phone_plan

        with tempfile.TemporaryDirectory() as tmp:
            orig_storage = web_ui.STORAGE
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                client = TestClient(web_ui.app)
                sess = client.post("/api/account/session", json={}).json()
                tok = sess["token"]
                uid = sess["user_id"]

                # 1) Direct app open + queue bridge
                r1 = client.post(
                    "/api/phone/command",
                    json={"token": tok, "command": "WhatsApp kholo", "use_ai": False},
                )
                self.assertEqual(r1.status_code, 200)
                d1 = r1.json()
                self.assertEqual(d1["user_id"], uid)
                self.assertEqual(d1["actions"][0]["type"], "open_app")
                self.assertEqual(d1["actions"][0]["package"], "com.whatsapp")
                self.assertFalse(d1["requires_confirm"])

                # 2) Screen-context match + flashlight + navigation
                r2 = client.post(
                    "/api/phone/command",
                    json={
                        "token": tok,
                        "command": "Place Order tap karo",
                        "screen_context": {"package": "com.shop", "clickable_texts": ["Cancel", "Place Order"]},
                        "use_ai": False,
                    },
                )
                self.assertEqual(r2.json()["actions"][0]["type"], "tap_text")

                r_torch = client.post("/api/phone/command", json={"token": tok, "command": "Torch on karo", "use_ai": False})
                self.assertEqual(r_torch.json()["actions"][0]["setting"], "flashlight")
                self.assertEqual(r_torch.json()["actions"][0]["value"], "on")

                # 3) Sensitive UPI command flags requires_confirm=True
                r_pay = client.post(
                    "/api/phone/command",
                    json={"token": tok, "command": "UPI se 500 pay click Pay Now", "use_ai": False},
                )
                self.assertTrue(r_pay.json()["requires_confirm"])

                # 4) Android device polls queued actions, acks execution, and reports online status
                poll = client.get(f"/api/phone/poll?token={tok}&device_name=Pixel8&active_app=com.whatsapp").json()
                self.assertGreaterEqual(len(poll["batches"]), 2)
                batch_id = poll["batches"][0]["batch_id"]
                ack = client.post(
                    "/api/phone/ack",
                    json={"token": tok, "batch_id": batch_id, "ok": True, "detail": "open_app:ok", "active_app": "com.whatsapp"},
                )
                self.assertEqual(ack.status_code, 200)
                st = client.get(f"/api/phone/status?token={tok}").json()
                self.assertTrue(st["connected"])
                self.assertEqual(st["device_name"], "Pixel8")

                # 5) Prompt size stays compact and LLM JSON parser handles fenced/raw JSON
                prompt = build_phone_control_prompt("Swiggy kholkar order screen dikhao", {"package": "home", "clickable_texts": ["Swiggy"]})
                self.assertLess(len(prompt), 1600)
                parsed = parse_llm_phone_plan('```json\n{"speak":"Swiggy khol raha hoon","requires_confirm":false,"actions":[{"type":"open_app","app_name":"Swiggy","package":"in.swiggy.android"}]}\n```')
                self.assertEqual(parsed["actions"][0]["package"], "in.swiggy.android")
            finally:
                web_ui.STORAGE = orig_storage

    def test_scheduled_calls_auto_answer_github_sync_and_offline_ack(self) -> None:
        from github_sync import GitHubRepoSync

        with tempfile.TemporaryDirectory() as tmp:
            orig_storage = web_ui.STORAGE
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                client = TestClient(web_ui.app)
                sess = client.post("/api/account/session", json={}).json()
                tok = sess["token"]
                uid = sess["user_id"]

                # 1) Schedule dated call with spoken script
                r1 = client.post(
                    "/api/phone/command",
                    json={
                        "token": tok,
                        "command": "15 Dec 10:30 AM ko Rahul ko call lagana aur bolna meeting ready hai",
                        "use_ai": False,
                    },
                )
                self.assertEqual(r1.status_code, 200)
                d1 = r1.json()
                self.assertEqual(d1["source"], "scheduler")
                task = d1["scheduled_task"]
                self.assertIsNotNone(task)
                self.assertEqual(task["actions"][0]["type"], "call_contact")
                self.assertIn("Rahul", task["actions"][0]["name"])
                self.assertEqual(task["call_script"], "meeting ready hai")
                self.assertGreater(task["trigger_at_ms"], 0)

                # 2) Configure incoming call auto-answer rule
                r2 = client.post(
                    "/api/phone/command",
                    json={
                        "token": tok,
                        "command": "agar call aaye to 6 sec baad utha lena aur bolna main driving kar raha hoon",
                        "use_ai": False,
                    },
                )
                self.assertEqual(r2.status_code, 200)
                rule = r2.json()["call_rule"]
                self.assertTrue(rule["enabled"])
                self.assertEqual(rule["delay_sec"], 6)
                self.assertIn("driving kar raha hoon", rule["reply_script"])

                # 3) Normal chat message also schedules into local + GitHub store cleanly
                chat_job = client.post(
                    "/api/jobs",
                    json={
                        "user_id": uid,
                        "mode": "chat",
                        "prompt": "5 minute baad YouTube kholo",
                    },
                )
                self.assertEqual(chat_job.status_code, 200)
                jid = chat_job.json()["job_id"]
                for _ in range(30):
                    snap = client.get(f"/api/jobs/{jid}").json()
                    if snap["status"] in ("completed", "failed"):
                        break
                    time.sleep(0.05)
                self.assertEqual(snap["status"], "completed")
                self.assertIn("Schedule save kar diya", snap["reply_text"])

                # 4) Offline pre-sync endpoint returns all tasks + call_rule
                sched_doc = client.get(f"/api/phone/schedules?token={tok}").json()
                self.assertEqual(len(sched_doc["tasks"]), 2)
                self.assertTrue(sched_doc["call_rule"]["enabled"])

                # 5) Offline ack updates execution history
                ack_resp = client.post(
                    "/api/phone/schedules/ack",
                    json={
                        "token": tok,
                        "task_id": task["task_id"],
                        "ok": True,
                        "detail": "call_contact:ok",
                        "executed_offline": True,
                    },
                )
                self.assertEqual(ack_resp.status_code, 200)
                self.assertTrue(ack_resp.json()["updated"])

                sched_after = client.get(f"/api/phone/schedules?token={tok}").json()
                matched = [t for t in sched_after["tasks"] if t["task_id"] == task["task_id"]][0]
                self.assertEqual(matched["status"], "executed")
                self.assertTrue(matched["executed_offline"])

                # 6) GitHub sync pushes schedules.json cleanly
                syncer = GitHubRepoSync(token="fake-token", repo="owner/repo")
                pushed: list[str] = []
                syncer._upsert_file = lambda path, data, message: pushed.append(path) or True  # type: ignore[method-assign]
                self.assertTrue(syncer.sync_schedules(web_ui.STORAGE, uid))
                self.assertIn(f"user_data/{uid}/schedules.json", pushed)
            finally:
                web_ui.STORAGE = orig_storage

    def test_web_task_agent_public_download_login_redaction_and_captcha_stop(self) -> None:
        import web_task_agent as wta

        with tempfile.TemporaryDirectory() as tmp:
            orig_storage = web_ui.STORAGE
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                client = TestClient(web_ui.app)
                uid = "web_tester"

                # 1) Public web page -> quick text copy/summary
                with mock.patch(
                    "web_task_agent.fast_http_probe",
                    return_value={
                        "ok": True,
                        "kind": "html",
                        "url": "https://docs.example.com/guide",
                        "has_captcha": False,
                        "has_password": False,
                        "text": "Welcome to Example Docs. Here is the complete pricing & setup documentation with all API details and step by step instructions for deploying fast Python services reliably in production across servers." * 2,
                        "links": [{"label": "Report PDF", "url": "https://docs.example.com/report.pdf"}],
                    },
                ):
                    j1 = client.post(
                        "/api/jobs",
                        json={"user_id": uid, "mode": "chat", "prompt": "https://docs.example.com/guide is website se information lao"},
                    ).json()
                    for _ in range(30):
                        s1 = client.get(f"/api/jobs/{j1['job_id']}").json()
                        if s1["status"] == "completed":
                            break
                        time.sleep(0.02)
                    self.assertIn("Copied Information", s1["reply_text"])
                    self.assertIn("Example Docs", s1["reply_text"])

                # 2) Direct file download -> stored in chat attachments & downloadable
                def fake_dl_probe(url: str, **kw):
                    if url.endswith(".pdf"):
                        return {
                            "ok": True,
                            "kind": "binary",
                            "url": url,
                            "content_type": "text/plain",
                            "filename": "notes.txt",
                            "bytes": b"Methyl downloaded file content 123",
                        }
                    return {"ok": True, "kind": "html", "url": url, "has_captcha": False, "has_password": False, "text": "x" * 250, "links": []}

                with mock.patch("web_task_agent.fast_http_probe", side_effect=fake_dl_probe):
                    j2 = client.post(
                        "/api/jobs",
                        json={"user_id": uid, "mode": "chat", "prompt": "https://docs.example.com/notes.pdf download karke lao"},
                    ).json()
                    for _ in range(30):
                        s2 = client.get(f"/api/jobs/{j2['job_id']}").json()
                        if s2["status"] == "completed":
                            break
                        time.sleep(0.02)
                    self.assertEqual(len(s2["output_attachments"]), 1)
                    att_name = s2["output_attachments"][0]["name"]
                    dl_check = client.get(f"/api/chats/{j2['chat_id']}/attachment?user_id={uid}&path={att_name}")
                    self.assertEqual(dl_check.status_code, 200)
                    self.assertIn(b"Methyl downloaded file", dl_check.content)

                # 3) Login-required portal -> asks for ID/Pass -> user sends creds -> password redacted from disk!
                with mock.patch(
                    "web_task_agent.fast_http_probe",
                    return_value={
                        "ok": True,
                        "kind": "html",
                        "url": "https://portal.example.com/login",
                        "has_captcha": False,
                        "has_password": True,
                        "text": "Sign in",
                        "links": [],
                    },
                ):
                    j3 = client.post(
                        "/api/jobs",
                        json={"user_id": uid, "mode": "chat", "prompt": "https://portal.example.com/login se mera invoice lao"},
                    ).json()
                    for _ in range(30):
                        s3 = client.get(f"/api/jobs/{j3['job_id']}").json()
                        if s3["status"] == "completed":
                            break
                        time.sleep(0.02)
                    cid_portal = j3["chat_id"]
                    self.assertIn("login maang rahi hai", s3["reply_text"])
                    self.assertIsNotNone(wta.get_pending_web_task(uid, cid_portal))

                with mock.patch(
                    "web_task_agent._run_playwright_interactive",
                    return_value={
                        "status": "completed",
                        "reply": "Login success! Copied Information: Invoice #442 Paid.",
                        "attachments": [],
                    },
                ) as mock_pw:
                    j4 = client.post(
                        "/api/jobs",
                        json={"user_id": uid, "chat_id": cid_portal, "mode": "chat", "prompt": "id: akash@test.com pass: UltraSecret99!"},
                    ).json()
                    for _ in range(30):
                        s4 = client.get(f"/api/jobs/{j4['job_id']}").json()
                        if s4["status"] == "completed":
                            break
                        time.sleep(0.02)
                    self.assertIn("Invoice #442 Paid", s4["reply_text"])
                    self.assertEqual(mock_pw.call_args.kwargs["credentials"], ("akash@test.com", "UltraSecret99!"))

                    # Critical security check: plaintext password MUST NOT be persisted in chat.json or token_brain.json
                    chat_raw = web_ui.STORAGE.chat_meta_path(uid, cid_portal).read_text(encoding="utf-8")
                    self.assertNotIn("UltraSecret99!", chat_raw)
                    self.assertIn("********", chat_raw)

                # 4) CAPTCHA gate -> stops cleanly without bypassing
                with mock.patch(
                    "web_task_agent.fast_http_probe",
                    return_value={
                        "ok": True,
                        "kind": "html",
                        "url": "https://botcheck.example.com",
                        "has_captcha": True,
                        "has_password": False,
                        "text": "Verify you are human",
                        "links": [],
                    },
                ):
                    j5 = client.post(
                        "/api/jobs",
                        json={"user_id": uid, "mode": "chat", "prompt": "https://botcheck.example.com dekho"},
                    ).json()
                    for _ in range(30):
                        s5 = client.get(f"/api/jobs/{j5['job_id']}").json()
                        if s5["status"] == "completed":
                            break
                        time.sleep(0.02)
                    self.assertIn("CAPTCHA", s5["reply_text"])
            finally:
                web_ui.STORAGE = orig_storage

    def test_ollama_client_offline_pack_and_single_voice_composer(self) -> None:
        from ollama_client import OllamaClient

        with tempfile.TemporaryDirectory() as tmp:
            orig_storage = web_ui.STORAGE
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                client = TestClient(web_ui.app)
                sess = client.post("/api/account/session", json={}).json()
                tok = sess["token"]
                uid = sess["user_id"]

                chat_id = web_ui.STORAGE.create_chat(uid, title="Memory Chat")["chat_id"]
                web_ui.STORAGE.append_message(uid, chat_id, role="user", content="Mera naam Akash hai")
                web_ui.STORAGE.learn_tokens(uid, "kese ho app", "Main mast hun aap batao")
                pack = client.get(f"/api/phone/offline-pack?token={tok}").json()
                self.assertEqual(pack["user_id"], uid)
                self.assertIn("schedules", pack)
                self.assertIn("kese", pack["token_brain"]["tokens"])
                self.assertTrue(any("Akash" in m["content"] for m in pack["recent_memory"]))

                # Verify single unified composer has integrated micBtn
                html = client.get("/").text
                self.assertIn('id="micBtn"', html)
                self.assertIn("startVoiceControl()", html)

                # Verify OllamaClient streaming parser & chat mode routing
                ol = OllamaClient(base_url="http://127.0.0.1:11434", model="methyl")
                ol.list_models = lambda: ["methyl:latest", "qwen2.5:7b"]  # type: ignore[method-assign]
                self.assertEqual(ol.resolve_model(), "methyl:latest")

                chunks = [
                    b'{"message":{"content":"Main Methyl"},"done":false}\n',
                    b'{"message":{"content":" hoon bhai!"},"done":true}\n',
                ]

                class FakeResp(list):
                    def __enter__(self):
                        return self

                    def __exit__(self, *a):
                        return False

                with mock.patch("ollama_client.urllib.request.urlopen", return_value=FakeResp(chunks)):
                    self.assertEqual(ol.ask("kese ho"), "Main Methyl hoon bhai!")
            finally:
                web_ui.STORAGE = orig_storage

    def test_phone_bidirectional_data_sync_and_app_update_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            orig_storage = web_ui.STORAGE
            web_ui.STORAGE = UserProjectStorage(root=Path(tmp))
            try:
                client = TestClient(web_ui.app)
                sess = client.post("/api/account/session", json={}).json()
                tok = sess["token"]
                uid = sess["user_id"]

                # Push phone offline chat turns & call rule up to server
                sync_res = client.post(
                    "/api/phone/sync-data",
                    json={
                        "token": tok,
                        "user_id": uid,
                        "chat_id": "offline_sync",
                        "turns": [
                            {"role": "user", "content": "mera fav colour blue hai"},
                            {"role": "assistant", "content": "Note kar liya bhai, tera fav colour blue hai!"},
                        ],
                        "schedules": [
                            {"call_rule": {"enabled": True, "delay_sec": 4, "reply_script": "Main Methyl bol raha hoon."}}
                        ],
                    },
                )
                self.assertEqual(sync_res.status_code, 200)
                body = sync_res.json()
                self.assertTrue(body["ok"])
                self.assertEqual(body["synced_turns"], 2)
                self.assertEqual(body["synced_schedules"], 1)
                self.assertIn("blue", body["token_brain"]["tokens"])
                self.assertTrue(body["schedules"]["call_rule"]["enabled"])

                # App version & web_ui native chat routing verification
                ver = client.get("/api/app/version")
                self.assertEqual(ver.status_code, 200)
                vdata = ver.json()
                self.assertGreaterEqual(vdata["version_code"], 2)
                html = client.get("/").text
                self.assertIn('id="appUpdateBtn"', html)
                self.assertIn('if (typeof window.MethylNative !== "undefined")', html)
            finally:
                web_ui.STORAGE = orig_storage


if __name__ == "__main__":
    unittest.main()
