"""Methyl AI Web UI — clean ChatGPT/Gemini conversational workspace with memory & GitHub sync."""

from __future__ import annotations

import asyncio
import base64
import hmac
import io
import json
import os
import secrets
import signal
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
import zipfile
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from account_qr import (
    decode_methyl_qr_from_bytes,
    generate_methyl_qr_card_png,
    issue_jwt,
    make_qr_payload,
    parse_qr_payload,
    verify_jwt,
)

from api_client import DemoTestClient
from browser_client import load_saved_google_cookies
from browser_worker import BrowserWorker
from code_utils import clean_gemini_reply, resolve_safe_path
from auto_trainer import AutonomousTrainer
from config import WorkflowConfig
from document_utils import guess_mime_type
from fast_api_client import FastGeminiApiClient, load_runtime_api_key
from github_sync import GitHubRepoSync
from ollama_client import OllamaClient
from phone_agent import (
    PhoneDeviceHub,
    build_phone_control_prompt,
    parse_llm_phone_plan,
    plan_local_phone_actions,
)
from phone_scheduler import (
    cancel_scheduled_task,
    load_user_schedules,
    mark_schedule_executed,
    parse_schedule_from_command,
    save_scheduled_task,
    update_call_rule,
)
from storage import UserProjectStorage, sanitize_id
from web_task_agent import detect_web_task_intent, redact_credentials, run_web_task
from workflow import CodeGenerationWorkflow


BROWSER_WORKER = BrowserWorker()
STORAGE = UserProjectStorage()
GITHUB_SYNC = GitHubRepoSync()
PHONE_HUB = PhoneDeviceHub()
RUNTIME_AUTH_FILE = Path("/tmp/methyl_runtime_auth.json")
_RESTORED_USERS_THIS_BOOT: set[str] = set()
_RESTORE_LOCK = threading.Lock()


def _has_active_user_jobs() -> bool:
    with JOBS_LOCK:
        return any(j.status in ("queued", "running") for j in JOBS.values())


AUTO_TRAINER = AutonomousTrainer(
    storage=STORAGE,
    github_sync=GITHUB_SYNC,
    browser_worker=BROWSER_WORKER,
    is_user_busy_fn=_has_active_user_jobs,
)


def _ensure_user_restored_once(user_id: str) -> None:
    if not GITHUB_SYNC.enabled:
        return
    uid = sanitize_id(user_id, "default")
    with _RESTORE_LOCK:
        if uid in _RESTORED_USERS_THIS_BOOT:
            return
        _RESTORED_USERS_THIS_BOOT.add(uid)
    try:
        GITHUB_SYNC.restore_user_data(STORAGE, uid)
    except Exception:
        with _RESTORE_LOCK:
            _RESTORED_USERS_THIS_BOOT.discard(uid)


def _load_runtime_auth() -> dict:
    if not RUNTIME_AUTH_FILE.is_file():
        return {}
    try:
        raw = json.loads(RUNTIME_AUTH_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_runtime_auth(data: dict) -> None:
    RUNTIME_AUTH_FILE.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(RUNTIME_AUTH_FILE, 0o600)
    except Exception:
        pass


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if GITHUB_SYNC.enabled:
        print(f"[GITHUB SYNC] Enabled for repo: {GITHUB_SYNC.repo}", flush=True)
    else:
        print("[GITHUB SYNC WARN] GITHUB_TOKEN is not set — set GITHUB_TOKEN in Render Environment or UI Storage Setup.", flush=True)
    has_api_key = bool(load_runtime_api_key())
    if not has_api_key and (os.getenv("RENDER") or os.getenv("HEADLESS", "").lower() in ("1", "true", "yes")):
        threading.Thread(target=BROWSER_WORKER.warmup, daemon=True).start()
    if "unittest" not in sys.modules and GITHUB_SYNC.enabled:
        threading.Thread(target=lambda: GITHUB_SYNC.restore_training_corpus(STORAGE), daemon=True).start()
    if "unittest" not in sys.modules and AUTO_TRAINER.enabled:
        AUTO_TRAINER.start()
        print("[AUTO-TRAIN] 24/7 autonomous AI training loop enabled.", flush=True)
    yield
    AUTO_TRAINER.stop()


app = FastAPI(title="Methyl — AI Code Studio", version="1.0.0", lifespan=_lifespan)


class JobRequest(BaseModel):
    prompt: str = ""
    user_id: str = "default"
    chat_id: str | None = None
    project_name: str | None = None
    mode: str = "chat"  # chat | demo | browser_fast | browser_persistent | browser_cdp
    attachments: list[str] = Field(default_factory=list)


class SaveEditedImageRequest(BaseModel):
    user_id: str = "default"
    filename: str = "studio_edit.png"
    data_url: str


class AuthApiKeyRequest(BaseModel):
    api_key: str


class AuthCookiesRequest(BaseModel):
    cookies_json: str


class GitHubSyncConfigRequest(BaseModel):
    token: str
    repo: str = "aakash7911/opera_Methyl_0.01"
    user_id: str = "default"


class AccountSessionRequest(BaseModel):
    token: str = ""
    legacy_user_id: str = ""
    force_new: bool = False


class PhoneCommandRequest(BaseModel):
    command: str
    token: str = ""
    user_id: str = "default"
    chat_id: str = ""
    screen_context: dict = Field(default_factory=dict)
    auto_queue: bool = True
    use_ai: bool = True
    tz_offset_minutes: int = 330


class PhoneAckRequest(BaseModel):
    token: str = ""
    user_id: str = "default"
    batch_id: str = ""
    ok: bool = True
    detail: str = ""
    active_app: str = ""


class ScheduleAckRequest(BaseModel):
    token: str = ""
    user_id: str = "default"
    task_id: str
    ok: bool = True
    detail: str = ""
    executed_offline: bool = False


class PhoneSyncDataRequest(BaseModel):
    token: str = ""
    user_id: str = "default"
    chat_id: str = "offline_sync"
    turns: list[dict] = Field(default_factory=list)
    schedules: list[dict] = Field(default_factory=list)


@dataclass
class JobState:
    job_id: str
    user_id: str = "default"
    chat_id: str = ""
    status: str = "queued"  # queued | running | completed | failed
    logs: list[str] = field(default_factory=list)
    stream_text: str = ""
    reply_text: str = ""
    project_dir: Path | None = None
    output_attachments: list[dict] = field(default_factory=list)
    error: str | None = None


JOBS: dict[str, JobState] = {}
JOBS_LOCK = threading.Lock()
JOB_STORE_DIR = Path("/tmp/opera_methyl_jobs")


def _persist_job_locked(job: JobState) -> None:
    try:
        JOB_STORE_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "job_id": job.job_id,
            "user_id": job.user_id,
            "chat_id": job.chat_id,
            "status": job.status,
            "logs": job.logs,
            "reply_text": job.reply_text,
            "project_dir": str(job.project_dir) if job.project_dir else None,
            "output_attachments": job.output_attachments,
            "error": job.error,
        }
        (JOB_STORE_DIR / f"{job.job_id}.json").write_text(json.dumps(payload), encoding="utf-8")
    except Exception:
        pass


def _get_job_or_load(job_id: str) -> JobState | None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            return job
    disk_file = JOB_STORE_DIR / f"{job_id}.json"
    if not disk_file.is_file():
        return None
    try:
        raw = json.loads(disk_file.read_text(encoding="utf-8"))
        return JobState(
            job_id=raw["job_id"],
            user_id=raw.get("user_id", "default"),
            chat_id=raw.get("chat_id", ""),
            status=raw.get("status", "failed"),
            logs=raw.get("logs", []),
            reply_text=raw.get("reply_text", ""),
            project_dir=Path(raw["project_dir"]) if raw.get("project_dir") else None,
            output_attachments=raw.get("output_attachments", []),
            error=raw.get("error"),
        )
    except Exception:
        return None


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Methyl — AI Studio</title>
  <style>
    :root {
      --bg: #080514;
      --bg-panel: rgba(19, 13, 38, 0.90);
      --bg-card: rgba(24, 17, 48, 0.92);
      --bg-input: #0e0920;
      --border: rgba(168, 85, 247, 0.28);
      --border-glow: rgba(168, 85, 247, 0.60);
      --text: #f1f5f9;
      --muted: #9ca3af;
      --grad: linear-gradient(90deg, #38bdf8 0%, #8b5cf6 50%, #ec4899 100%);
      --grad-soft: linear-gradient(135deg, rgba(56,189,248,0.16), rgba(168,85,247,0.16), rgba(236,72,153,0.16));
    }
    * {
      box-sizing: border-box;
      scrollbar-width: thin;
      scrollbar-color: rgba(168, 85, 247, 0.38) transparent;
    }
    *::-webkit-scrollbar { width: 7px; height: 7px; }
    *::-webkit-scrollbar-track { background: transparent; }
    *::-webkit-scrollbar-thumb {
      background: rgba(168, 85, 247, 0.35);
      border-radius: 999px;
    }
    *::-webkit-scrollbar-thumb:hover { background: rgba(168, 85, 247, 0.65); }
    html, body { height: 100%; margin: 0; background: var(--bg); }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
      color: var(--text);
      background-color: var(--bg);
      background-image:
        radial-gradient(circle at 18% 12%, rgba(139, 92, 246, 0.16), transparent 42%),
        radial-gradient(circle at 84% 82%, rgba(236, 72, 153, 0.12), transparent 44%),
        linear-gradient(rgba(139, 92, 246, 0.06) 1px, transparent 1px),
        linear-gradient(90deg, rgba(139, 92, 246, 0.06) 1px, transparent 1px);
      background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }

    /* Header */
    .topbar {
      height: 58px;
      margin: 10px 14px 0;
      padding: 0 16px;
      border-radius: 14px;
      background: var(--bg-panel);
      border: 1px solid var(--border);
      box-shadow: 0 0 24px rgba(139, 92, 246, 0.16);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-shrink: 0;
      backdrop-filter: blur(12px);
    }
    .brand-left { display: flex; align-items: center; gap: 12px; min-width: 0; }
    .menu-btn {
      background: rgba(139, 92, 246, 0.14);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 9px;
      width: 36px;
      height: 36px;
      cursor: pointer;
      font-size: 1.05rem;
      display: grid;
      place-items: center;
      flex-shrink: 0;
    }
    .brand-logo {
      font-size: 1.32rem;
      font-weight: 800;
      letter-spacing: 0.3px;
      background: var(--grad);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      flex-shrink: 0;
    }
    .chat-title-pill {
      color: #c4b5fd;
      font-size: 0.84rem;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 280px;
    }
    .pill {
      padding: 6px 13px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      border: 1px solid var(--border);
      background: rgba(20, 14, 42, 0.9);
      color: var(--text);
      text-decoration: none;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: border-color 0.15s, transform 0.15s;
    }
    .pill:hover { border-color: var(--border-glow); transform: translateY(-1px); }
    .pill.grad {
      background: var(--grad);
      color: #fff;
      border: none;
      box-shadow: 0 0 16px rgba(168, 85, 247, 0.38);
    }
    .top-actions { display: flex; align-items: center; gap: 8px; }

    /* Workspace */
    .workspace {
      flex: 1;
      display: flex;
      gap: 12px;
      padding: 12px 14px 14px;
      min-height: 0;
    }

    /* Sidebar */
    .sidebar {
      width: 265px;
      background: var(--bg-panel);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 14px;
      flex-shrink: 0;
      overflow-y: auto;
      backdrop-filter: blur(12px);
    }
    .sidebar.collapsed { display: none; }
    .new-chat-btn {
      width: 100%;
      padding: 11px 14px;
      border-radius: 12px;
      border: none;
      background: var(--grad);
      color: #fff;
      font-weight: 700;
      font-size: 0.92rem;
      cursor: pointer;
      box-shadow: 0 4px 18px rgba(168, 85, 247, 0.35);
    }
    .sec-label {
      font-size: 0.72rem;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: #a78bfa;
      font-weight: 700;
      margin-bottom: 6px;
    }
    .history-list { display: flex; flex-direction: column; gap: 6px; overflow-y: auto; flex: 1 1 auto; min-height: 80px; }
    .hist-item {
      padding: 9px 10px;
      border-radius: 10px;
      border: 1px solid transparent;
      background: rgba(14, 9, 32, 0.65);
      color: var(--muted);
      font-size: 0.82rem;
      cursor: pointer;
      text-align: left;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .hist-item:hover, .hist-item.active {
      border-color: var(--border);
      color: var(--text);
      background: rgba(139, 92, 246, 0.16);
    }
    .sync-card {
      font-size: 0.76rem;
      color: var(--muted);
      border-top: 1px solid rgba(168, 85, 247, 0.2);
      padding-top: 10px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .account-box {
      border: 1px solid rgba(56, 189, 248, 0.35);
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.12), rgba(139, 92, 246, 0.16), rgba(236, 72, 153, 0.12));
      border-radius: 12px;
      padding: 10px 11px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      cursor: pointer;
      transition: transform 0.15s, border-color 0.15s;
    }
    .account-box:hover { transform: translateY(-1px); border-color: #ec4899; }
    .account-meta { display: flex; flex-direction: column; min-width: 0; }
    .account-badge { font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.06em; color: #38bdf8; font-weight: 700; }
    .account-meta strong { font-size: 0.84rem; color: #f8fafc; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .account-cta {
      font-size: 0.72rem;
      font-weight: 700;
      padding: 4px 8px;
      border-radius: 8px;
      background: rgba(168, 85, 247, 0.25);
      color: #f5d0fe;
      flex-shrink: 0;
    }
    .account-modal-card {
      width: min(500px, 100%);
      height: auto;
      max-height: 92vh;
      overflow-y: auto;
    }
    .account-body {
      padding: 16px 18px 20px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 14px;
      text-align: center;
    }
    .qr-preview-img {
      width: 268px;
      max-width: 100%;
      border-radius: 18px;
      border: 1px solid rgba(168, 85, 247, 0.5);
      box-shadow: 0 12px 32px rgba(139, 92, 246, 0.35);
      background: #0e0922;
    }
    .account-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      justify-content: center;
      width: 100%;
    }
    .account-hint {
      font-size: 0.8rem;
      color: #cbd5e1;
      line-height: 1.45;
      margin: 0;
    }
    .account-status {
      font-size: 0.8rem;
      color: #38bdf8;
      min-height: 18px;
    }

    /* Chat Area */
    .chat-main {
      flex: 1;
      background: var(--bg-panel);
      border: 1px solid var(--border);
      border-radius: 16px;
      display: flex;
      flex-direction: column;
      min-width: 0;
      min-height: 0;
      backdrop-filter: blur(12px);
    }
    .chat-scroll {
      flex: 1;
      overflow-y: auto;
      padding: 22px 18px;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }

    /* Welcome Hero */
    .hero { max-width: 760px; margin: auto; text-align: center; padding: 20px 10px; }
    .hero-title {
      font-size: 2.3rem;
      font-weight: 800;
      margin: 0 0 8px;
      background: var(--grad);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }
    .hero-sub { color: var(--muted); font-size: 0.96rem; margin-bottom: 24px; }
    .starter-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      text-align: left;
    }
    @media (max-width: 760px) {
      .topbar { height: 42px; margin: 0 4px 0; padding: 0 8px; border-radius: 11px; }
      .workspace { padding: 3px 4px 4px; gap: 6px; }
      .chat-main { border-radius: 12px; }
      .chat-scroll { padding: 12px 10px; gap: 12px; }
      .msg-row { gap: 8px; }
      .avatar { width: 28px; height: 28px; border-radius: 8px; font-size: 0.78rem; }
      .bubble-user { padding: 8px 12px; font-size: 0.9rem; max-width: 84%; }
      .bubble-ai { padding: 10px 12px; border-radius: 14px; }
      .thinking-row { gap: 6px; font-size: 0.8rem; white-space: nowrap; }
      .sparkle { font-size: 0.95rem; }
      .typing-dots span { width: 5px; height: 5px; margin: 0 1.5px; }
      .hero { padding: 10px 6px; }
      .hero-title { font-size: 1.65rem; }
      .hero-sub { font-size: 0.84rem; margin-bottom: 12px; }
      .starter-grid { grid-template-columns: 1fr; gap: 8px; }
      .sidebar { position: fixed; width: 224px; left: 4px; top: 44px; bottom: 6px; padding: 8px 9px; gap: 7px; border-radius: 12px; z-index: 40; }
      .new-chat-btn { padding: 7px 11px; font-size: 0.8rem; border-radius: 9px; }
      .sec-label { font-size: 0.64rem; margin-bottom: 4px; }
      .history-list { gap: 4px; }
      .hist-item { padding: 7px 9px; font-size: 0.78rem; border-radius: 8px; }
      .chat-title-pill, #appUpdateBtn { display: none; }
      .composer-wrap { padding: 4px 6px 8px; }
      .composer-shell { padding: 5px 8px; border-radius: 26px; }
      .composer { align-items: center; gap: 6px; }
      .attach-btn { width: 34px; height: 34px; border-radius: 50%; font-size: 1rem; }
      .composer textarea { font-size: 0.92rem; padding: 6px 2px; min-height: 22px; max-height: 110px; line-height: 1.35; }
      .send-btn { width: 36px; height: 36px; padding: 0; border-radius: 50%; font-size: 1.05rem; display: grid; place-items: center; }
    }
    .starter-card {
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 13px 14px;
      cursor: pointer;
      transition: border-color 0.15s, transform 0.15s;
    }
    .starter-card:hover { border-color: #a855f7; transform: translateY(-2px); background: var(--grad-soft); }
    .starter-card strong { display: block; font-size: 0.9rem; margin-bottom: 3px; color: #e9d5ff; }
    .starter-card span { font-size: 0.8rem; color: var(--muted); }

    /* Chat Bubbles */
    .msg-row {
      max-width: 860px;
      width: 100%;
      margin: 0 auto;
      display: flex;
      gap: 12px;
      align-items: flex-start;
    }
    .msg-row.user { justify-content: flex-end; }
    .avatar {
      width: 34px;
      height: 34px;
      border-radius: 10px;
      background: var(--grad);
      display: grid;
      place-items: center;
      font-weight: 800;
      font-size: 0.92rem;
      flex-shrink: 0;
      box-shadow: 0 0 14px rgba(168, 85, 247, 0.4);
    }
    .bubble-user {
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.16), rgba(168, 85, 247, 0.22));
      border: 1px solid rgba(168, 85, 247, 0.45);
      border-radius: 16px 16px 4px 16px;
      padding: 9px 14px;
      max-width: 78%;
      font-size: 0.94rem;
      line-height: 1.45;
    }
    .user-text { white-space: pre-wrap; word-break: break-word; }
    .msg-meta { font-size: 0.68rem; color: var(--muted); margin-top: 4px; opacity: 0.72; }
    .bubble-ai {
      flex: 1;
      min-width: 0;
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 14px 16px;
    }

    /* Methyl Thinking Shimmer */
    .thinking-row {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      font-size: 0.82rem;
      color: #c4b5fd;
      font-weight: 600;
      white-space: nowrap;
    }
    .sparkle {
      display: inline-block;
      font-size: 0.96rem;
      background: var(--grad);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      animation: pulseOrb 1.2s ease-in-out infinite;
    }
    @keyframes pulseOrb {
      0%, 100% { transform: scale(0.9) rotate(0deg); opacity: 0.6; }
      50% { transform: scale(1.25) rotate(20deg); opacity: 1; }
    }
    .typing-dots span {
      display: inline-block;
      width: 6px;
      height: 6px;
      margin: 0 2px;
      border-radius: 50%;
      background: #a855f7;
      animation: bounceDot 1.1s infinite ease-in-out;
    }
    .typing-dots span:nth-child(2) { animation-delay: 0.18s; background: #38bdf8; }
    .typing-dots span:nth-child(3) { animation-delay: 0.36s; background: #ec4899; }
    @keyframes bounceDot {
      0%, 80%, 100% { transform: translateY(0); opacity: 0.45; }
      40% { transform: translateY(-5px); opacity: 1; }
    }

    /* Prose & Code Rendering */
    .ai-prose {
      font-size: 0.95rem;
      line-height: 1.68;
      color: var(--text);
      word-break: break-word;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .ai-p { margin: 0; white-space: pre-wrap; }
    .ai-h {
      margin: 4px 0 0;
      font-size: 1rem;
      font-weight: 700;
      color: #e9d5ff;
      letter-spacing: 0.2px;
    }
    .ai-list {
      margin: 0;
      padding-left: 20px;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .ai-list li { line-height: 1.6; }
    .ai-strong { color: #f8fafc; font-weight: 700; }
    .ai-inline-code {
      background: rgba(139, 92, 246, 0.18);
      border: 1px solid rgba(168, 85, 247, 0.34);
      color: #7dd3fc;
      padding: 1px 6px;
      border-radius: 6px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.85em;
    }
    .code-card {
      margin: 12px 0 4px;
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      background: #060311;
    }
    .code-toolbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 7px 12px;
      background: rgba(30, 20, 60, 0.85);
      border-bottom: 1px solid var(--border);
      font-size: 0.78rem;
      color: #c4b5fd;
    }
    .code-pre {
      margin: 0;
      padding: 13px;
      max-height: 380px;
      overflow: auto;
      font-size: 0.83rem;
      line-height: 1.5;
      color: #e2e8f0;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      white-space: pre;
    }

    /* Unified Project Files Bar */
    .project-bar {
      max-width: 860px;
      margin: 0 auto 8px;
      width: 100%;
      padding: 9px 14px;
      border-radius: 12px;
      background: rgba(15, 10, 34, 0.9);
      border: 1px solid var(--border);
      display: none;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }
    .file-tabs { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
    .file-tab {
      background: var(--bg-input);
      border: 1px solid var(--border);
      color: #cbd5e1;
      padding: 4px 10px;
      border-radius: 8px;
      font-size: 0.77rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      cursor: pointer;
    }
    .file-tab:hover { border-color: #38bdf8; color: #fff; }

    /* Composer & Attachments */
    .composer-wrap { padding: 6px 16px 12px; }
    .composer-shell {
      max-width: 820px;
      margin: 0 auto;
      background: var(--bg-input);
      border: 1px solid var(--border-glow);
      border-radius: 26px;
      padding: 7px 10px;
      box-shadow: 0 0 22px rgba(139, 92, 246, 0.18);
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .chat-main.drag-over {
      border-color: #38bdf8;
      box-shadow: inset 0 0 36px rgba(56, 189, 248, 0.16);
    }
    .pending-bar {
      display: none;
      flex-wrap: wrap;
      gap: 8px;
      padding-bottom: 4px;
      border-bottom: 1px solid rgba(168, 85, 247, 0.22);
    }
    .pending-chip {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      background: rgba(24, 17, 48, 0.95);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 4px 8px;
      font-size: 0.78rem;
      color: #e9d5ff;
      max-width: 240px;
    }
    .pending-chip img {
      width: 28px;
      height: 28px;
      object-fit: cover;
      border-radius: 6px;
      flex-shrink: 0;
    }
    .pending-chip span {
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .chip-remove {
      background: none;
      border: none;
      color: var(--muted);
      cursor: pointer;
      font-size: 0.9rem;
      padding: 0 2px;
      line-height: 1;
    }
    .chip-remove:hover { color: #f472b6; }
    .composer {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .attach-btn {
      width: 36px;
      height: 36px;
      border-radius: 50%;
      border: 1px solid var(--border);
      background: rgba(139, 92, 246, 0.14);
      color: #e9d5ff;
      cursor: pointer;
      font-size: 1.1rem;
      display: grid;
      place-items: center;
      flex-shrink: 0;
      transition: border-color 0.15s, background 0.15s;
    }
    .attach-btn:hover { border-color: #38bdf8; background: rgba(56, 189, 248, 0.18); }
    .composer textarea {
      flex: 1;
      min-width: 0;
      background: transparent;
      border: none;
      color: var(--text);
      font-size: 0.95rem;
      font-family: inherit;
      resize: none;
      min-height: 24px;
      max-height: 130px;
      outline: none;
      line-height: 1.4;
      padding: 5px 4px;
    }
    .send-btn {
      width: 38px;
      height: 38px;
      background: var(--grad);
      color: #fff;
      border: none;
      border-radius: 50%;
      padding: 0;
      font-weight: 800;
      font-size: 1.1rem;
      cursor: pointer;
      flex-shrink: 0;
      display: grid;
      place-items: center;
      box-shadow: 0 0 16px rgba(236, 72, 153, 0.35);
    }
    .send-btn:disabled { opacity: 0.5; cursor: not-allowed; }

    /* Attachment Previews inside Bubbles */
    .att-strip {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 8px;
    }
    .att-img-card {
      background: rgba(10, 6, 24, 0.85);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 6px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      max-width: 260px;
    }
    .att-img-card img {
      max-width: 246px;
      max-height: 220px;
      border-radius: 8px;
      object-fit: contain;
      cursor: pointer;
      background: #05030d;
    }
    .att-img-actions {
      display: flex;
      gap: 6px;
      justify-content: space-between;
      align-items: center;
      font-size: 0.74rem;
      color: var(--muted);
    }
    .att-doc-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 10px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: rgba(14, 9, 32, 0.85);
      color: #c4b5fd;
      font-size: 0.78rem;
      text-decoration: none;
    }
    .att-doc-pill:hover { border-color: #38bdf8; color: #fff; }

    /* Interactive Photo Studio Modal */
    .studio-body {
      flex: 1;
      display: grid;
      grid-template-columns: 1fr 290px;
      min-height: 0;
    }
    @media (max-width: 760px) {
      .studio-body { grid-template-columns: 1fr; overflow-y: auto; }
    }
    .studio-canvas-wrap {
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 16px;
      background: #060311;
      overflow: auto;
    }
    .studio-canvas-wrap canvas {
      max-width: 100%;
      max-height: 100%;
      border-radius: 10px;
      box-shadow: 0 0 24px rgba(0, 0, 0, 0.65);
    }
    .studio-controls {
      padding: 14px;
      border-left: 1px solid var(--border);
      background: rgba(16, 11, 34, 0.95);
      display: flex;
      flex-direction: column;
      gap: 11px;
      overflow-y: auto;
      font-size: 0.82rem;
    }
    .studio-ctrl label {
      display: flex;
      justify-content: space-between;
      color: #c4b5fd;
      margin-bottom: 3px;
      font-weight: 600;
    }
    .studio-ctrl input[type="range"] { width: 100%; accent-color: #a855f7; }
    .preset-row { display: flex; flex-wrap: wrap; gap: 6px; }
    .studio-input {
      width: 100%;
      background: var(--bg-input);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 9px;
      color: var(--text);
      font-size: 0.82rem;
    }

    /* Modal */
    .modal-bg {
      position: fixed;
      inset: 0;
      background: rgba(4, 2, 12, 0.85);
      display: none;
      align-items: center;
      justify-content: center;
      z-index: 60;
      padding: 20px;
    }
    .modal-card {
      width: min(1020px, 100%);
      height: min(84vh, 760px);
      background: #0f0a22;
      border: 1px solid var(--border-glow);
      border-radius: 14px;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .modal-head {
      padding: 10px 14px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid var(--border);
    }
    .modal-frame { flex: 1; border: none; background: #fff; width: 100%; }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand-left">
      <button class="menu-btn" onclick="toggleSidebar()" title="Menu">☰</button>
      <div class="brand-logo">Methyl</div>
      <span id="chatTitlePill" class="chat-title-pill">New Chat</span>
    </div>
    <div class="top-actions">
      <button id="appUpdateBtn" class="pill" onclick="triggerAppUpdate()" title="Check &amp; Update Methyl App">⬇ Update</button>
      <a id="downloadLink" class="pill grad" href="#" style="display:none;">Download ZIP</a>
    </div>
  </header>

  <div class="workspace">
    <aside id="sidebar" class="sidebar">
      <button class="new-chat-btn" onclick="newChat()">+ New Chat</button>

      <div style="display:flex; flex-direction:column; min-height:0; flex:1;">
        <div class="sec-label">Your Chats &amp; Projects</div>
        <div id="historyList" class="history-list"></div>
      </div>

      <div id="methylProfileFooter" style="display:flex; flex-direction:column;">
        <div id="qrSlideDrawer" style="max-height:0; overflow:hidden; opacity:0; transition:max-height 0.25s ease,opacity 0.2s ease; border-radius:12px; background:rgba(14,9,32,0.92); border:0 solid rgba(168,85,247,0.35);">
          <div style="display:flex; gap:6px; margin-bottom:8px;">
            <input id="slideNameInput" placeholder="Apna naam likhein..." style="flex:1; min-width:0; background:#080514; border:1px solid rgba(168,85,247,0.35); border-radius:8px; color:#fff; padding:5px 8px; font-size:12px; outline:none;" />
            <button onclick="saveDisplayName(document.getElementById('slideNameInput').value)" style="border:none; border-radius:8px; padding:5px 9px; font-size:11px; font-weight:700; background:var(--grad); color:#fff; cursor:pointer;">Save</button>
          </div>
          <div style="display:flex; flex-direction:column; align-items:center; gap:8px;">
            <img id="slideQrImg" style="width:136px; height:136px; border-radius:12px; border:1px solid rgba(168,85,247,0.45); background:#080514;" alt="QR" />
            <div style="display:flex; gap:6px; width:100%;">
              <a id="slideDownloadQrBtn" class="hist-item" href="#" download="methyl_account_qr.png" style="flex:1; text-align:center; color:#f5d0fe; border:1px solid rgba(168,85,247,0.4); padding:6px 4px; font-size:11px; text-decoration:none;">⬇ Download QR</a>
              <button class="hist-item" onclick="document.getElementById('qrUploadInput').click()" style="flex:1; text-align:center; color:#93c5fd; border:1px solid rgba(56,189,248,0.35); padding:6px 4px; font-size:11px;">📤 Restore</button>
            </div>
          </div>
        </div>
        <button id="methylProfileTrigger" title="My QR Account" onclick="toggleQrSlideDrawer()" style="display:flex; align-items:center; justify-content:space-between; gap:8px; width:100%; padding:7px 8px; border-radius:10px; background:rgba(139,92,246,0.12); border:1px solid rgba(168,85,247,0.32); color:#f8fafc; cursor:pointer;">
          <div style="display:flex; align-items:center; gap:8px; min-width:0;">
            <div id="methylProfileAv" style="width:24px; height:24px; border-radius:50%; background:var(--grad); display:grid; place-items:center; font-weight:800; font-size:11px; flex-shrink:0;">M</div>
            <span id="sidebarUserId" style="font-size:12px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">My Account</span>
          </div>
          <span id="methylProfileChev" style="font-size:11px; color:#c4b5fd;">▴</span>
        </button>
      </div>
    </aside>

    <main id="chatMain" class="chat-main" ondragover="handleDragOver(event)" ondragleave="handleDragLeave(event)" ondrop="handleDropFiles(event)">
      <div id="chatScroll" class="chat-scroll">
        <div id="welcomeHero" class="hero">
          <h1 class="hero-title">Hello, I'm Methyl</h1>
          <div class="hero-sub">
            Baat karein, photo bhejkar edit karwayein, PDF/DOC/code read karwayein ya koi bhi project banwayein — poori memory ke saath.
          </div>
          <div class="starter-grid">
            <div class="starter-card" onclick="useStarter('Ek futuristic cosmic purple cyberpunk city ki photo banao')">
              <strong>Create AI Photo</strong>
              <span>Kisi bhi topic, logo, poster ya avatar ki AI photo banwayein</span>
            </div>
            <div class="starter-card" onclick="document.getElementById('fileInput').click()">
              <strong>Edit Photo &amp; Read Docs</strong>
              <span>Photo bhejkar edit karein ya PDF / Word / Code file samjhein</span>
            </div>
            <div class="starter-card" onclick="document.getElementById('fileInput').click()">
              <strong>Read PDF / Docs / Code</strong>
              <span>PDF, Word (.docx), CSV, TXT, JSON ya code file samjhein &amp; summarize karein</span>
            </div>
            <div class="starter-card" onclick="useStarter('Ek colorful neon dark login page bnao HTML me smooth animations ke saath')">
              <strong>Colorful Code Studio</strong>
              <span>HTML/CSS/Python/React projects + Live Preview</span>
            </div>
          </div>
        </div>
      </div>

      <div id="projectBar" class="project-bar">
        <div class="file-tabs" id="projectFileTabs"></div>
        <div style="display:flex; gap:8px;">
          <button id="barPreviewBtn" class="pill" style="display:none;" onclick="previewProjectHtml()">▶ Live Preview</button>
        </div>
      </div>

      <div class="composer-wrap">
        <div class="composer-shell">
          <div id="pendingBar" class="pending-bar"></div>
          <div class="composer">
            <input
              id="fileInput"
              type="file"
              multiple
              accept="image/*,.pdf,.docx,.txt,.md,.csv,.json,.py,.js,.ts,.tsx,.jsx,.html,.css,.xml,.yaml,.yml,.sql,.log"
              style="display:none;"
              onchange="handleFileSelect(this.files)"
            />
            <button class="attach-btn" onclick="document.getElementById('fileInput').click()" title="Attach Photo, PDF, Word, or Code file">+</button>
            <textarea
              id="prompt"
              rows="1"
              placeholder="Ask Methyl..."
              oninput="autoGrow(this)"
              onkeydown="handleComposerKey(event)"
              onpaste="handleComposerPaste(event)"
            ></textarea>
            <button id="micBtn" class="attach-btn" onclick="startVoiceControl()" title="Voice Command &amp; Chat">🎤</button>
            <button id="startBtn" class="send-btn" onclick="sendMessage()" title="Send">↑</button>
          </div>
        </div>
      </div>
    </main>
  </div>

  <div id="previewModal" class="modal-bg" onclick="if(event.target===this) closeHtmlModal()">
    <div class="modal-card">
      <div class="modal-head">
        <strong id="modalTitle">Live Preview</strong>
        <button class="pill" onclick="closeHtmlModal()">Close ✕</button>
      </div>
      <iframe id="modalFrame" class="modal-frame" sandbox="allow-scripts"></iframe>
    </div>
  </div>

  <div id="studioModal" class="modal-bg" onclick="if(event.target===this) closeStudioModal()">
    <div class="modal-card">
      <div class="modal-head">
        <strong id="studioTitle">Methyl Photo Studio</strong>
        <div style="display:flex; gap:8px;">
          <button class="pill" onclick="downloadStudioImage()">⬇ Download</button>
          <button class="pill grad" onclick="saveStudioImageToChat()">💾 Save to Chat</button>
          <button class="pill" onclick="closeStudioModal()">Close ✕</button>
        </div>
      </div>
      <div class="studio-body">
        <div class="studio-canvas-wrap">
          <canvas id="studioCanvas"></canvas>
        </div>
        <div class="studio-controls">
          <div class="preset-row">
            <button class="pill" onclick="applyStudioPreset('reset')">Reset</button>
            <button class="pill" onclick="applyStudioPreset('bw')">B&amp;W</button>
            <button class="pill" onclick="applyStudioPreset('vintage')">Vintage</button>
            <button class="pill" onclick="applyStudioPreset('pop')">Neon Pop</button>
            <button class="pill" onclick="applyStudioPreset('warm')">Warm</button>
          </div>
          <div class="studio-ctrl">
            <label><span>Brightness</span><span id="valBright">100%</span></label>
            <input id="rngBright" type="range" min="40" max="200" value="100" oninput="renderStudio()" />
          </div>
          <div class="studio-ctrl">
            <label><span>Contrast</span><span id="valContrast">100%</span></label>
            <input id="rngContrast" type="range" min="40" max="220" value="100" oninput="renderStudio()" />
          </div>
          <div class="studio-ctrl">
            <label><span>Saturation</span><span id="valSat">100%</span></label>
            <input id="rngSat" type="range" min="0" max="220" value="100" oninput="renderStudio()" />
          </div>
          <div class="studio-ctrl">
            <label><span>Blur</span><span id="valBlur">0px</span></label>
            <input id="rngBlur" type="range" min="0" max="14" value="0" step="0.5" oninput="renderStudio()" />
          </div>
          <div class="studio-ctrl">
            <label><span>Sepia</span><span id="valSepia">0%</span></label>
            <input id="rngSepia" type="range" min="0" max="100" value="0" oninput="renderStudio()" />
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button class="pill" onclick="rotateStudio(90)">↻ Rotate 90°</button>
            <button class="pill" onclick="flipStudio()">⇄ Flip H</button>
          </div>
          <div class="studio-ctrl">
            <label><span>Text Overlay</span></label>
            <input id="studioText" class="studio-input" type="text" placeholder="Photo par text likhein..." oninput="renderStudio()" />
          </div>
        </div>
      </div>
    </div>
  </div>

  <div id="accountModal" class="modal-bg" onclick="if(event.target===this) closeAccountModal()">
    <div class="modal-card account-modal-card">
      <div class="modal-head">
        <strong id="accountModalTitle">🪪 My Methyl QR Account</strong>
        <button class="pill" onclick="closeAccountModal()">Close ✕</button>
      </div>
      <div class="account-body">
        <img id="accountQrPreview" class="qr-preview-img" alt="Methyl Account QR Pass" />
        <p id="accountWelcomeNote" class="account-hint">
          Yehi aapka Methyl account pass hai. JWT token browser mein saved hai — naye phone ya logout ke baad purani chat wapas laane ke liye is QR ko Download karke rakhein.
        </p>
        <div class="account-actions">
          <a id="downloadQrBtn" class="pill grad" href="#" download="methyl_account_qr.png">⬇ Download QR Pass</a>
          <button class="pill" onclick="document.getElementById('qrUploadInput').click()">📤 Upload QR to Restore</button>
          <button class="pill" onclick="logoutAndNewAccount()" title="Logout karke naya QR account banayein">🔄 New / Logout</button>
        </div>
        <input id="qrUploadInput" type="file" accept="image/*" style="display:none;" onchange="uploadQrRecovery(this.files)" />
        <div id="accountStatusMsg" class="account-status"></div>
        <button class="pill" style="width:100%; justify-content:center;" onclick="closeAccountModal()">✨ Continue to Chat</button>
      </div>
    </div>
  </div>

  <script>
    let authToken = localStorage.getItem("methyl_jwt") || "";
    let currentUser = localStorage.getItem("methyl_user") || "";
    let activeQrUrl = "";
    let activeChatId = null;
    let activeJobId = null;
    let pollTimer = null;
    let wordTimer = null;
    let targetStreamText = "";
    let displayedWords = 0;
    let currentStreamingBubble = null;
    let projectFilesCache = {};
    let activeHtmlFile = null;
    let pendingAttachments = [];
    let activeUploadPromises = [];
    let studioState = { img: null, name: "photo.png", rotate: 0, flipH: false };

    function getDisplayName() {
      const uid = currentUser || localStorage.getItem("methyl_user") || "";
      const n = (uid && localStorage.getItem("methyl_display_name_" + uid)) || localStorage.getItem("methyl_display_name") || "";
      return n.trim() || "My Account";
    }

    function saveDisplayName(val) {
      const clean = String(val || "").trim();
      if (!clean) return;
      const uid = currentUser || localStorage.getItem("methyl_user") || "";
      if (uid) localStorage.setItem("methyl_display_name_" + uid, clean);
      localStorage.setItem("methyl_display_name", clean);
      updateAccountUi(currentUser, authToken, activeQrUrl);
    }

    function toggleQrSlideDrawer() {
      const drawer = document.getElementById("qrSlideDrawer");
      const chev = document.getElementById("methylProfileChev");
      if (!drawer) return;
      const isOpen = drawer.dataset.open !== "1";
      drawer.dataset.open = isOpen ? "1" : "0";
      drawer.style.maxHeight = isOpen ? "300px" : "0";
      drawer.style.opacity = isOpen ? "1" : "0";
      drawer.style.padding = isOpen ? "10px" : "0";
      drawer.style.borderWidth = isOpen ? "1px" : "0";
      drawer.style.marginBottom = isOpen ? "6px" : "0";
      if (chev) chev.textContent = isOpen ? "▾" : "▴";
      if (isOpen) {
        const inp = document.getElementById("slideNameInput");
        const cur = getDisplayName();
        if (inp && !inp.value && cur !== "My Account") inp.value = cur;
      }
    }

    function updateAccountUi(userId, token, qrUrl) {
      currentUser = userId || currentUser || "default";
      if (token) {
        authToken = token;
        localStorage.setItem("methyl_jwt", authToken);
      }
      localStorage.setItem("methyl_user", currentUser);
      activeQrUrl = qrUrl || (authToken ? `/api/account/qr?token=${encodeURIComponent(authToken)}` : "");

      const displayName = getDisplayName();
      const topLabel = document.getElementById("userLabel");
      if (topLabel) topLabel.textContent = displayName;
      const sideLabel = document.getElementById("sidebarUserId");
      if (sideLabel) sideLabel.textContent = displayName;
      const avEl = document.getElementById("methylProfileAv");
      if (avEl) avEl.textContent = (displayName.charAt(0) || "M").toUpperCase();

      const qrImg = document.getElementById("accountQrPreview");
      const slideQr = document.getElementById("slideQrImg");
      const dlBtn = document.getElementById("downloadQrBtn");
      const slideDl = document.getElementById("slideDownloadQrBtn");
      if (qrImg && activeQrUrl) {
        qrImg.src = activeQrUrl + "&_v=" + Date.now();
      }
      if (slideQr && activeQrUrl) {
        slideQr.src = activeQrUrl + "&_v=" + Date.now();
      }
      if (dlBtn && activeQrUrl) {
        dlBtn.href = activeQrUrl + "&download=1";
        dlBtn.download = `methyl_account_${currentUser}.png`;
        dlBtn.style.display = "inline-flex";
      }
      if (slideDl && activeQrUrl) {
        slideDl.href = activeQrUrl + "&download=1";
        slideDl.download = `methyl_account_${currentUser}.png`;
      }
    }

    function openAccountModal(isFirstVisit = false) {
      const title = document.getElementById("accountModalTitle");
      const msg = document.getElementById("accountStatusMsg");
      if (msg) msg.textContent = "";
      if (title) {
        title.textContent = isFirstVisit
          ? "🎉 Welcome to Methyl — Save Your QR Pass"
          : "🪪 My Methyl QR Account (" + currentUser + ")";
      }
      updateAccountUi(currentUser, authToken, activeQrUrl);
      document.getElementById("accountModal").style.display = "flex";
    }

    function closeAccountModal() {
      document.getElementById("accountModal").style.display = "none";
    }

    async function initAccountSession(forceNew = false, retryCount = 0) {
      if (!forceNew && currentUser) {
        renderCachedChatList(currentUser);
      }
      try {
        const legacyId = !forceNew ? (localStorage.getItem("methyl_user") || "") : "";
        const res = await fetch("/api/account/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            token: forceNew ? "" : authToken,
            legacy_user_id: legacyId,
            force_new: forceNew,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Account session error");
        updateAccountUi(data.user_id, data.token, data.qr_url);
        await refreshChatList();

        if (data.is_new && !localStorage.getItem("methyl_qr_seen_" + data.user_id)) {
          localStorage.setItem("methyl_qr_seen_" + data.user_id, "1");
          openAccountModal(true);
        }
      } catch (err) {
        console.error(err);
        if (!currentUser) currentUser = localStorage.getItem("methyl_user") || "default";
        updateAccountUi(currentUser, authToken, activeQrUrl);
        renderCachedChatList(currentUser);
        await refreshChatList();
        if (retryCount < 3) {
          setTimeout(() => initAccountSession(false, retryCount + 1), 3500);
        }
      }
    }

    async function logoutAndNewAccount() {
      const msg = document.getElementById("accountStatusMsg");
      if (msg) msg.textContent = "Naya account aur QR banaya ja raha hai...";
      localStorage.removeItem("methyl_jwt");
      localStorage.removeItem("methyl_user");
      authToken = "";
      activeQrUrl = "";
      newChat();
      await initAccountSession(true);
      if (msg) msg.textContent = `Logged into fresh account: ${currentUser} (Purane account ke liye apna purana QR upload kar sakte hain).`;
    }

    async function uploadQrRecovery(fileList) {
      const files = Array.from(fileList || []);
      if (!files.length) return;
      const file = files[0];
      const statusEl = document.getElementById("accountStatusMsg");
      if (statusEl) statusEl.textContent = "QR read ho raha hai aur purani chats restore ki ja rahi hain...";

      let detectedText = "";
      try {
        if (typeof BarcodeDetector !== "undefined") {
          const detector = new BarcodeDetector({ formats: ["qr_code"] });
          const bmp = await createImageBitmap(file);
          const found = await detector.detect(bmp);
          if (found && found.length && found[0].rawValue) {
            detectedText = found[0].rawValue.trim();
          }
        }
      } catch (_e) {}

      try {
        const form = new FormData();
        form.append("file", file);
        if (detectedText) form.append("qr_text", detectedText);
        const res = await fetch("/api/account/qr/login", { method: "POST", body: form });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "QR verify nahi ho paya");

        updateAccountUi(data.user_id, data.token, data.qr_url);
        localStorage.setItem("methyl_qr_seen_" + data.user_id, "1");
        newChat();
        await refreshChatList();
        if (data.chats && data.chats.length > 0) {
          await loadChat(data.chats[0].chat_id);
        }
        if (statusEl) statusEl.textContent = `Welcome back ${data.user_id}! Purani history & chats load ho gayi hain ✓`;
        document.getElementById("accountModalTitle").textContent = "🪪 Restored Account (" + data.user_id + ")";
      } catch (err) {
        if (statusEl) statusEl.textContent = "Error: " + err.message;
      } finally {
        document.getElementById("qrUploadInput").value = "";
      }
    }

    function toggleSidebar() {
      const sb = document.getElementById("sidebar");
      sb.classList.toggle("collapsed");
      if (!sb.classList.contains("collapsed")) {
        refreshChatList();
      }
    }

    document.addEventListener("click", function(ev) {
      if (window.innerWidth > 760) return;
      const sb = document.getElementById("sidebar");
      if (!sb || sb.classList.contains("collapsed")) return;
      const tgt = ev.target;
      if (sb.contains(tgt) || (tgt && tgt.closest && tgt.closest(".menu-btn"))) return;
      ev.preventDefault();
      ev.stopPropagation();
      sb.classList.add("collapsed");
    }, true);

    function autoGrow(el) {
      el.style.height = "auto";
      el.style.height = Math.min(el.scrollHeight, 170) + "px";
    }

    function useStarter(text) {
      const ta = document.getElementById("prompt");
      ta.value = text;
      autoGrow(ta);
      ta.focus();
    }

    function handleComposerKey(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    }

    function escapeHtml(str) {
      return String(str || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function ensureChatId() {
      if (!activeChatId) {
        activeChatId = "chat_" + Math.random().toString(16).slice(2, 10);
      }
      return activeChatId;
    }

    function attachmentUrl(chatId, name) {
      return `/api/chats/${encodeURIComponent(chatId)}/attachment?user_id=${encodeURIComponent(currentUser)}&path=${encodeURIComponent(name)}`;
    }

    function renderPendingBar() {
      const bar = document.getElementById("pendingBar");
      bar.innerHTML = "";
      if (pendingAttachments.length === 0) {
        bar.style.display = "none";
        return;
      }
      bar.style.display = "flex";
      pendingAttachments.forEach((att, idx) => {
        const chip = document.createElement("div");
        chip.className = "pending-chip";
        if (att.kind === "image") {
          const im = document.createElement("img");
          im.src = att.url;
          im.alt = att.name;
          chip.appendChild(im);
        } else {
          const icon = document.createElement("span");
          icon.textContent = "📄";
          chip.appendChild(icon);
        }
        const label = document.createElement("span");
        label.textContent = att.name;
        label.title = att.summary || att.name;
        const rm = document.createElement("button");
        rm.className = "chip-remove";
        rm.textContent = "✕";
        rm.onclick = () => {
          pendingAttachments.splice(idx, 1);
          renderPendingBar();
        };
        chip.appendChild(label);
        chip.appendChild(rm);
        bar.appendChild(chip);
      });
    }

    async function uploadFiles(fileList) {
      const files = Array.from(fileList || []);
      if (!files.length) return;
      const cid = ensureChatId();
      const form = new FormData();
      form.append("user_id", currentUser);
      files.forEach((f) => form.append("files", f));
      const bar = document.getElementById("pendingBar");
      bar.style.display = "flex";
      const loadingChip = document.createElement("div");
      loadingChip.className = "pending-chip";
      loadingChip.textContent = `Uploading ${files.length} file(s)...`;
      bar.appendChild(loadingChip);

      const jobPromise = (async () => {
        try {
          const res = await fetch(`/api/chats/${encodeURIComponent(cid)}/upload`, { method: "POST", body: form });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Upload failed");
          (data.attachments || []).forEach((att) => pendingAttachments.push(att));
          refreshChatList();
        } catch (err) {
          alert("Upload error: " + err.message);
        } finally {
          loadingChip.remove();
          renderPendingBar();
          document.getElementById("fileInput").value = "";
        }
      })();
      activeUploadPromises.push(jobPromise);
      await jobPromise;
      activeUploadPromises = activeUploadPromises.filter((p) => p !== jobPromise);
    }

    function handleFileSelect(files) {
      uploadFiles(files);
    }

    function handleDragOver(e) {
      e.preventDefault();
      document.getElementById("chatMain").classList.add("drag-over");
    }

    function handleDragLeave(e) {
      e.preventDefault();
      document.getElementById("chatMain").classList.remove("drag-over");
    }

    function handleDropFiles(e) {
      e.preventDefault();
      document.getElementById("chatMain").classList.remove("drag-over");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        uploadFiles(e.dataTransfer.files);
      }
    }

    function handleComposerPaste(e) {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      const files = [];
      for (const item of items) {
        if (item.kind === "file") {
          const f = item.getAsFile();
          if (f) files.push(f);
        }
      }
      if (files.length) {
        e.preventDefault();
        uploadFiles(files);
      }
    }

    function buildAttachmentStrip(attachments, chatId) {
      if (!attachments || !attachments.length) return null;
      const strip = document.createElement("div");
      strip.className = "att-strip";
      const cid = chatId || activeChatId;
      attachments.forEach((att) => {
        const url = att.url || (cid ? attachmentUrl(cid, att.name) : "");
        if (att.kind === "image" && url) {
          const card = document.createElement("div");
          card.className = "att-img-card";
          const img = document.createElement("img");
          img.src = url;
          img.alt = att.name;
          img.onclick = () => openPhotoStudio(url, att.name);
          const actions = document.createElement("div");
          actions.className = "att-img-actions";
          const editBtn = document.createElement("button");
          editBtn.className = "pill";
          editBtn.style.padding = "3px 8px";
          editBtn.textContent = "🎨 Studio";
          editBtn.onclick = () => openPhotoStudio(url, att.name);
          const dl = document.createElement("a");
          dl.className = "pill";
          dl.style.padding = "3px 8px";
          dl.href = url;
          dl.download = att.name;
          dl.textContent = "⬇";
          actions.appendChild(editBtn);
          actions.appendChild(dl);
          card.appendChild(img);
          card.appendChild(actions);
          strip.appendChild(card);
        } else {
          const pill = document.createElement("a");
          pill.className = "att-doc-pill";
          pill.href = url || "#";
          pill.target = "_blank";
          pill.title = att.summary || att.name;
          pill.textContent = "📄 " + att.name;
          strip.appendChild(pill);
        }
      });
      return strip;
    }

    function appendInlineNodes(text, targetEl) {
      const tokenRe = /(`[^`]+`|\\*\\*[^*]+\\*\\*|\\*[^*\\n]+\\*)/g;
      let last = 0;
      let m;
      while ((m = tokenRe.exec(text)) !== null) {
        if (m.index > last) {
          targetEl.appendChild(document.createTextNode(text.slice(last, m.index)));
        }
        const tok = m[0];
        if (tok.startsWith("`") && tok.endsWith("`")) {
          const code = document.createElement("code");
          code.className = "ai-inline-code";
          code.textContent = tok.slice(1, -1);
          targetEl.appendChild(code);
        } else if (tok.startsWith("**") && tok.endsWith("**")) {
          const st = document.createElement("strong");
          st.className = "ai-strong";
          st.textContent = tok.slice(2, -2);
          targetEl.appendChild(st);
        } else {
          const em = document.createElement("em");
          em.textContent = tok.slice(1, -1);
          targetEl.appendChild(em);
        }
        last = tokenRe.lastIndex;
      }
      if (last < text.length) {
        targetEl.appendChild(document.createTextNode(text.slice(last)));
      }
    }

    function buildRichProseNode(proseText) {
      const wrap = document.createElement("div");
      wrap.className = "ai-prose";
      const lines = proseText.replace(/\\r\\n/g, "\\n").split("\\n");
      let listEl = null;
      let listTag = "";
      let paraLines = [];

      const flushPara = () => {
        if (!paraLines.length) return;
        const p = document.createElement("p");
        p.className = "ai-p";
        appendInlineNodes(paraLines.join("\\n"), p);
        wrap.appendChild(p);
        paraLines = [];
      };
      const flushList = () => {
        if (listEl) {
          wrap.appendChild(listEl);
          listEl = null;
          listTag = "";
        }
      };

      for (const rawLine of lines) {
        const trimmed = rawLine.trim();
        if (!trimmed) {
          flushPara();
          flushList();
          continue;
        }
        const hMatch = trimmed.match(/^#{1,4}\\s+(.+)$/);
        if (hMatch) {
          flushPara();
          flushList();
          const h = document.createElement("div");
          h.className = "ai-h";
          appendInlineNodes(hMatch[1], h);
          wrap.appendChild(h);
          continue;
        }
        const ulMatch = trimmed.match(/^(?:[-*•])\\s+(.+)$/);
        if (ulMatch) {
          flushPara();
          if (listTag !== "ul") {
            flushList();
            listEl = document.createElement("ul");
            listEl.className = "ai-list";
            listTag = "ul";
          }
          const li = document.createElement("li");
          appendInlineNodes(ulMatch[1], li);
          listEl.appendChild(li);
          continue;
        }
        const olMatch = trimmed.match(/^\\d+\\.\\s+(.+)$/);
        if (olMatch) {
          flushPara();
          if (listTag !== "ol") {
            flushList();
            listEl = document.createElement("ol");
            listEl.className = "ai-list";
            listTag = "ol";
          }
          const li = document.createElement("li");
          appendInlineNodes(olMatch[1], li);
          listEl.appendChild(li);
          continue;
        }
        flushList();
        paraLines.push(rawLine);
      }
      flushPara();
      flushList();
      return wrap;
    }

    function renderFormattedReply(rawText, containerEl) {
      const parts = [];
      const fenceRe = /```([a-zA-Z0-9_+-]*)\\n([\\s\\S]*?)```/g;
      let lastIdx = 0;
      let match;
      while ((match = fenceRe.exec(rawText)) !== null) {
        if (match.index > lastIdx) {
          parts.push({ type: "prose", text: rawText.slice(lastIdx, match.index) });
        }
        parts.push({ type: "code", lang: match[1] || "code", code: match[2] });
        lastIdx = fenceRe.lastIndex;
      }
      if (lastIdx < rawText.length) {
        const tail = rawText.slice(lastIdx);
        const openFence = tail.match(/```([a-zA-Z0-9_+-]*)\\n([\\s\\S]*)$/);
        if (openFence) {
          const before = tail.slice(0, openFence.index);
          if (before) parts.push({ type: "prose", text: before });
          parts.push({ type: "code", lang: openFence[1] || "code", code: openFence[2] });
        } else {
          parts.push({ type: "prose", text: tail });
        }
      }

      containerEl.innerHTML = "";
      parts.forEach((part) => {
        if (part.type === "prose") {
          const clean = part.text.trim();
          if (!clean) return;
          containerEl.appendChild(buildRichProseNode(clean));
        } else {
          const card = document.createElement("div");
          card.className = "code-card";
          const bar = document.createElement("div");
          bar.className = "code-toolbar";
          const title = document.createElement("span");
          title.textContent = part.lang;
          const copyBtn = document.createElement("button");
          copyBtn.className = "pill";
          copyBtn.style.padding = "3px 10px";
          copyBtn.textContent = "Copy";
          copyBtn.onclick = async () => {
            await navigator.clipboard.writeText(part.code);
            copyBtn.textContent = "Copied!";
            setTimeout(() => { copyBtn.textContent = "Copy"; }, 1200);
          };
          bar.appendChild(title);
          bar.appendChild(copyBtn);
          const pre = document.createElement("pre");
          pre.className = "code-pre";
          pre.textContent = part.code;
          card.appendChild(bar);
          card.appendChild(pre);
          containerEl.appendChild(card);
        }
      });
    }

    function appendMessageBubble(role, content, timestamp = "", attachments = []) {
      document.getElementById("welcomeHero").style.display = "none";
      const scroll = document.getElementById("chatScroll");

      const row = document.createElement("div");
      row.className = "msg-row" + (role === "user" ? " user" : "");

      if (role === "user") {
        const meta = timestamp ? `<div class="msg-meta">${escapeHtml(timestamp)}</div>` : "";
        row.innerHTML = `<div class="bubble-user"><div class="user-text">${escapeHtml(content)}</div>${meta}</div>`;
        const strip = buildAttachmentStrip(attachments, activeChatId);
        if (strip) row.querySelector(".bubble-user").insertBefore(strip, row.querySelector(".msg-meta"));
      } else {
        row.innerHTML = `
          <div class="avatar">M</div>
          <div class="bubble-ai">
            <div class="ai-content"></div>
            ${timestamp ? `<div class="msg-meta">${escapeHtml(timestamp)}</div>` : ""}
          </div>`;
        renderFormattedReply(content, row.querySelector(".ai-content"));
        const strip = buildAttachmentStrip(attachments, activeChatId);
        if (strip) row.querySelector(".bubble-ai").insertBefore(strip, row.querySelector(".msg-meta"));
      }
      scroll.appendChild(row);
      scroll.scrollTop = scroll.scrollHeight;
      return row;
    }

    function appendThinkingBubble() {
      document.getElementById("welcomeHero").style.display = "none";
      const scroll = document.getElementById("chatScroll");
      const row = document.createElement("div");
      row.className = "msg-row";
      row.innerHTML = `
        <div class="avatar">M</div>
        <div class="bubble-ai">
          <div class="thinking-row">
            <span class="sparkle">✦</span>
            <span>Thinking</span>
            <span class="typing-dots"><span></span><span></span><span></span></span>
          </div>
          <div class="ai-content" style="margin-top:8px;"></div>
        </div>`;
      scroll.appendChild(row);
      scroll.scrollTop = scroll.scrollHeight;
      return row;
    }

    function startWordStreamer(bubbleRow) {
      currentStreamingBubble = bubbleRow;
      displayedWords = 0;
      targetStreamText = "";
      if (wordTimer) clearInterval(wordTimer);

      wordTimer = setInterval(() => {
        if (!currentStreamingBubble || !targetStreamText) return;
        const words = targetStreamText.split(/(\\s+)/);
        if (displayedWords >= words.length) return;
        const step = Math.max(10, Math.ceil((words.length - displayedWords) / 2));
        displayedWords = Math.min(words.length, displayedWords + step);
        const slice = words.slice(0, displayedWords).join("");

        const thinking = currentStreamingBubble.querySelector(".thinking-row");
        if (thinking) thinking.style.display = "none";

        const contentEl = currentStreamingBubble.querySelector(".ai-content");
        if (!slice.includes("```")) {
          const cleanSlice = slice.replace(/\\*\\*/g, "");
          let p = contentEl.querySelector(".ai-p");
          if (!p || contentEl.children.length !== 1) {
            contentEl.innerHTML = "";
            const wrap = document.createElement("div");
            wrap.className = "ai-prose";
            p = document.createElement("p");
            p.className = "ai-p";
            wrap.appendChild(p);
            contentEl.appendChild(wrap);
          }
          p.textContent = cleanSlice;
        } else {
          renderFormattedReply(slice, contentEl);
        }
        const scroll = document.getElementById("chatScroll");
        scroll.scrollTop = scroll.scrollHeight;
      }, 10);
    }

    function renderChatListItems(chats) {
      const list = document.getElementById("historyList");
      if (!list) return;
      list.innerHTML = "";
      if (!chats || chats.length === 0) {
        const empty = document.createElement("div");
        empty.style.cssText = "font-size:0.76rem; color:var(--muted); padding:8px 6px; opacity:0.8;";
        empty.textContent = "Abhi koi purani chat nahi hai.";
        list.appendChild(empty);
        return;
      }
      chats.forEach((chat) => {
        const btn = document.createElement("button");
        btn.className = "hist-item" + (chat.chat_id === activeChatId ? " active" : "");
        btn.textContent = chat.title || "New Chat";
        btn.onclick = () => loadChat(chat.chat_id);
        list.appendChild(btn);
      });
    }

    function renderCachedChatList(uid) {
      if (!uid) return;
      try {
        const raw = localStorage.getItem("methyl_chats_cache_" + uid);
        if (!raw) return;
        const cached = JSON.parse(raw);
        if (Array.isArray(cached) && cached.length > 0) {
          renderChatListItems(cached);
        }
      } catch (_e) {}
    }

    async function refreshChatList() {
      const uid = currentUser || localStorage.getItem("methyl_user") || "default";
      try {
        const res = await fetch(`/api/chats?user_id=${encodeURIComponent(uid)}`);
        if (!res.ok) throw new Error("Failed to load chats");
        const data = await res.json();
        const syncEl = document.getElementById("syncStatus");
        if (syncEl) syncEl.textContent = data.github_sync ? "Cloud Backup: ON" : "Memory";

        const chats = Array.isArray(data.chats) ? data.chats : [];
        try {
          localStorage.setItem("methyl_chats_cache_" + uid, JSON.stringify(chats.slice(0, 60)));
        } catch (_e) {}
        renderChatListItems(chats);
      } catch (e) {
        console.error(e);
        renderCachedChatList(uid);
      }
    }

    function newChat() {
      stopJobWatchers();
      activeChatId = null;
      activeJobId = null;
      projectFilesCache = {};
      activeHtmlFile = null;
      pendingAttachments = [];
      renderPendingBar();
      document.getElementById("chatTitlePill").textContent = "New Chat";
      document.getElementById("downloadLink").style.display = "none";
      document.getElementById("projectBar").style.display = "none";
      document.getElementById("startBtn").disabled = false;
      const scroll = document.getElementById("chatScroll");
      scroll.querySelectorAll(".msg-row").forEach((n) => n.remove());
      document.getElementById("welcomeHero").style.display = "block";
      refreshChatList();
    }

    async function loadChat(chatId) {
      stopJobWatchers();
      activeChatId = chatId;
      pendingAttachments = [];
      renderPendingBar();
      const scroll = document.getElementById("chatScroll");
      scroll.querySelectorAll(".msg-row").forEach((n) => n.remove());
      const hero = document.getElementById("welcomeHero");
      if (hero) hero.style.display = "none";

      const res = await fetch(`/api/chats/${chatId}?user_id=${encodeURIComponent(currentUser)}`);
      if (!res.ok) return;
      const data = await res.json();
      document.getElementById("chatTitlePill").textContent = data.title || "Chat";
      (data.messages || []).forEach((m) => appendMessageBubble(m.role, m.content, m.timestamp || "", m.attachments || []));
      updateProjectFilesBar(data.files || []);
      if (window.innerWidth <= 760) {
        const sb = document.getElementById("sidebar");
        if (sb) sb.classList.add("collapsed");
      }
      refreshChatList();
    }

    async function updateProjectFilesBar(files) {
      const bar = document.getElementById("projectBar");
      const dl = document.getElementById("downloadLink");
      if (!activeChatId || !files || files.length === 0) {
        bar.style.display = "none";
        dl.style.display = "none";
        return;
      }

      bar.style.display = "flex";
      dl.href = `/api/chats/${activeChatId}/download?user_id=${encodeURIComponent(currentUser)}`;
      dl.style.display = "inline-flex";

      const tabs = document.getElementById("projectFileTabs");
      tabs.innerHTML = `<span style="font-size:0.78rem; color:#a78bfa;">Project Files:</span>`;
      activeHtmlFile = files.find((f) => f.toLowerCase().endsWith(".html")) || null;
      document.getElementById("barPreviewBtn").style.display = activeHtmlFile ? "inline-flex" : "none";

      files.forEach((fp) => {
        const btn = document.createElement("button");
        btn.className = "file-tab";
        btn.textContent = fp;
        btn.onclick = () => openProjectFileModal(fp);
        tabs.appendChild(btn);
      });
    }

    async function openProjectFileModal(filePath) {
      if (!activeChatId) return;
      const res = await fetch(`/api/chats/${activeChatId}/file?user_id=${encodeURIComponent(currentUser)}&path=${encodeURIComponent(filePath)}`);
      const data = await res.json();
      projectFilesCache[filePath] = data.content || "";
      if (filePath.toLowerCase().endsWith(".html")) {
        document.getElementById("modalTitle").textContent = "Live Preview — " + filePath;
        document.getElementById("modalFrame").srcdoc = projectFilesCache[filePath];
        document.getElementById("previewModal").style.display = "flex";
      } else {
        await navigator.clipboard.writeText(projectFilesCache[filePath]);
        alert(`Copied ${filePath} to clipboard!`);
      }
    }

    async function previewProjectHtml() {
      if (activeHtmlFile) await openProjectFileModal(activeHtmlFile);
    }

    function closeHtmlModal() {
      document.getElementById("previewModal").style.display = "none";
      document.getElementById("modalFrame").srcdoc = "";
    }

    function openPhotoStudio(url, name) {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => {
        studioState = { img, name: name || "photo.png", rotate: 0, flipH: false };
        document.getElementById("studioTitle").textContent = "Photo Studio — " + studioState.name;
        document.getElementById("studioText").value = "";
        applyStudioPreset("reset");
        document.getElementById("studioModal").style.display = "flex";
      };
      img.src = url;
    }

    function closeStudioModal() {
      document.getElementById("studioModal").style.display = "none";
    }

    function applyStudioPreset(preset) {
      let b = 100, c = 100, s = 100, bl = 0, sp = 0;
      if (preset === "bw") { s = 0; c = 120; }
      else if (preset === "vintage") { sp = 65; c = 110; b = 105; s = 85; }
      else if (preset === "pop") { s = 155; c = 125; b = 108; }
      else if (preset === "warm") { sp = 25; s = 125; b = 106; }
      document.getElementById("rngBright").value = b;
      document.getElementById("rngContrast").value = c;
      document.getElementById("rngSat").value = s;
      document.getElementById("rngBlur").value = bl;
      document.getElementById("rngSepia").value = sp;
      if (preset === "reset") {
        studioState.rotate = 0;
        studioState.flipH = false;
      }
      renderStudio();
    }

    function rotateStudio(deg) {
      studioState.rotate = (studioState.rotate + deg) % 360;
      renderStudio();
    }

    function flipStudio() {
      studioState.flipH = !studioState.flipH;
      renderStudio();
    }

    function renderStudio() {
      if (!studioState.img) return;
      const b = document.getElementById("rngBright").value;
      const c = document.getElementById("rngContrast").value;
      const s = document.getElementById("rngSat").value;
      const bl = document.getElementById("rngBlur").value;
      const sp = document.getElementById("rngSepia").value;
      document.getElementById("valBright").textContent = b + "%";
      document.getElementById("valContrast").textContent = c + "%";
      document.getElementById("valSat").textContent = s + "%";
      document.getElementById("valBlur").textContent = bl + "px";
      document.getElementById("valSepia").textContent = sp + "%";

      const img = studioState.img;
      const canvas = document.getElementById("studioCanvas");
      const maxEdge = 1400;
      const scale = Math.min(1, maxEdge / Math.max(img.width, img.height));
      const dw = Math.max(1, Math.round(img.width * scale));
      const dh = Math.max(1, Math.round(img.height * scale));
      const rad = (studioState.rotate * Math.PI) / 180;
      const swap = studioState.rotate === 90 || studioState.rotate === 270;
      canvas.width = swap ? dh : dw;
      canvas.height = swap ? dw : dh;

      const ctx = canvas.getContext("2d");
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.save();
      ctx.filter = `brightness(${b}%) contrast(${c}%) saturate(${s}%) blur(${bl}px) sepia(${sp}%)`;
      ctx.translate(canvas.width / 2, canvas.height / 2);
      ctx.rotate(rad);
      ctx.scale(studioState.flipH ? -1 : 1, 1);
      ctx.drawImage(img, -dw / 2, -dh / 2, dw, dh);
      ctx.restore();

      const overlay = document.getElementById("studioText").value.trim();
      if (overlay) {
        const fSize = Math.max(22, Math.round(canvas.width / 16));
        ctx.save();
        ctx.font = `700 ${fSize}px Inter, sans-serif`;
        ctx.textAlign = "center";
        ctx.fillStyle = "rgba(0,0,0,0.65)";
        ctx.fillText(overlay, canvas.width / 2 + 2, canvas.height - Math.max(20, fSize) + 2);
        ctx.fillStyle = "#ffffff";
        ctx.fillText(overlay, canvas.width / 2, canvas.height - Math.max(20, fSize));
        ctx.restore();
      }
    }

    function downloadStudioImage() {
      const canvas = document.getElementById("studioCanvas");
      const a = document.createElement("a");
      a.download = "studio_" + (studioState.name || "photo.png").replace(/\\.[^.]+$/, "") + ".png";
      a.href = canvas.toDataURL("image/png");
      a.click();
    }

    async function saveStudioImageToChat() {
      if (!studioState.img) return;
      const cid = ensureChatId();
      const canvas = document.getElementById("studioCanvas");
      const dataUrl = canvas.toDataURL("image/png");
      const fname = "studio_" + (studioState.name || "photo.png").replace(/\\.[^.]+$/, "") + ".png";
      try {
        const res = await fetch(`/api/chats/${encodeURIComponent(cid)}/save-edited-image`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ user_id: currentUser, filename: fname, data_url: dataUrl })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Save failed");
        pendingAttachments.push(data.attachment);
        renderPendingBar();
        appendMessageBubble("assistant", `Saved edited photo: ${data.attachment.name}`, "just now", [data.attachment]);
        closeStudioModal();
      } catch (err) {
        alert("Save failed: " + err.message);
      }
    }

    let jobEventSource = null;

    function stopJobWatchers() {
      if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
      if (jobEventSource) { jobEventSource.close(); jobEventSource = null; }
      if (wordTimer) { clearInterval(wordTimer); wordTimer = null; }
    }

    async function handleJobUpdate(data) {
      if (!data) return;
      if (data.stream_text) {
        targetStreamText = data.stream_text;
      }

      if (data.status === "completed" || data.status === "failed") {
        stopJobWatchers();
        document.getElementById("startBtn").disabled = false;

        if (currentStreamingBubble) {
          const thinking = currentStreamingBubble.querySelector(".thinking-row");
          if (thinking) thinking.style.display = "none";
          const finalBody = data.status === "completed"
            ? (data.reply_text || data.stream_text || "Done.")
            : ("Sorry, error aaya: " + (data.error || "Unknown error"));
          renderFormattedReply(finalBody, currentStreamingBubble.querySelector(".ai-content"));
          if (data.status === "completed" && window.methylActiveVoiceReply && typeof window.MethylNative !== "undefined" && typeof window.MethylNative.speakText === "function") {
            window.methylActiveVoiceReply = false;
            try { window.MethylNative.speakText(finalBody); } catch (_sp) {}
          } else {
            window.methylActiveVoiceReply = false;
          }
          if (data.output_attachments && data.output_attachments.length > 0) {
            const strip = buildAttachmentStrip(data.output_attachments, activeChatId);
            if (strip) currentStreamingBubble.querySelector(".bubble-ai").appendChild(strip);
          }
        }
        if (data.files && data.files.length > 0) {
          await updateProjectFilesBar(data.files);
        }
        refreshChatList();
      }
    }

    function startJobStream(jobId) {
      stopJobWatchers();
      startWordStreamer(currentStreamingBubble);
      if (typeof EventSource !== "undefined") {
        const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/stream`);
        jobEventSource = es;
        es.onmessage = (ev) => {
          try {
            handleJobUpdate(JSON.parse(ev.data));
          } catch (e) {}
        };
        es.onerror = () => {
          if (jobEventSource === es) {
            es.close();
            jobEventSource = null;
          }
          if (!pollTimer && activeJobId === jobId) {
            pollTimer = setInterval(pollJob, 100);
            pollJob();
          }
        };
      } else {
        pollTimer = setInterval(pollJob, 100);
        pollJob();
      }
    }

    async function sendMessage() {
      const promptEl = document.getElementById("prompt");
      if (activeUploadPromises.length > 0) {
        await Promise.all(activeUploadPromises);
      }
      let text = promptEl.value.trim();
      const attached = pendingAttachments.slice();
      if (!text && attached.length === 0) return;
      if (!text && attached.length > 0) {
        text = "Is attached photo/document ko padhkar aur samajhkar batao.";
      }

      document.getElementById("startBtn").disabled = true;
      promptEl.value = "";
      autoGrow(promptEl);
      pendingAttachments = [];
      renderPendingBar();

      if (typeof window.MethylNative !== "undefined") {
        const heroEl = document.getElementById("welcomeHero");
        if (heroEl) heroEl.style.display = "none";
      }
      appendMessageBubble("user", text, "just now", attached);

      if (typeof window.MethylNative !== "undefined") {
        const fromVoice = !!window.methylNextInputFromVoice;
        window.methylNextInputFromVoice = false;
        window.methylActiveVoiceReply = fromVoice;
        try {
          if (attached.length === 0 && typeof window.MethylNative.tryHandleLocalPhoneControl === "function") {
            const localActionReply = String(window.MethylNative.tryHandleLocalPhoneControl(text) || "").trim();
            if (localActionReply) {
              appendMessageBubble("assistant", localActionReply, "phone", []);
              if (fromVoice && typeof window.MethylNative.speakText === "function") {
                try { window.MethylNative.speakText(localActionReply); } catch (_sp) {}
              }
              window.methylActiveVoiceReply = false;
              document.getElementById("startBtn").disabled = false;
              if (typeof window.MethylNative.syncDataNow === "function" && navigator.onLine !== false) {
                try { window.MethylNative.syncDataNow(); } catch (_se) {}
              }
              return;
            }
          }
          if (navigator.onLine === false && typeof window.MethylNative.requestOfflineReply === "function") {
            const offlineThinking = appendThinkingBubble();
            startWordStreamer(offlineThinking);
            window.onMethylOfflineReply = function(replyText) {
              stopJobWatchers();
              document.getElementById("startBtn").disabled = false;
              const targetBubble = offlineThinking || currentStreamingBubble;
              const cleanReply = String(replyText || "Done.").replace(/\\\\n/g, "\\n").trim();
              if (targetBubble) {
                const thinking = targetBubble.querySelector(".thinking-row");
                if (thinking) thinking.style.display = "none";
                const aiBox = targetBubble.querySelector(".ai-content");
                if (aiBox && typeof renderFormattedReply === "function") {
                  renderFormattedReply(cleanReply, aiBox);
                } else if (aiBox) {
                  aiBox.textContent = cleanReply;
                }
              } else if (cleanReply) {
                appendMessageBubble("assistant", cleanReply, "local", []);
              }
              currentStreamingBubble = null;
              window.methylActiveVoiceReply = false;
              if (typeof window.MethylNative.syncDataNow === "function" && navigator.onLine !== false) {
                try { window.MethylNative.syncDataNow(); } catch (_se) {}
              }
            };
            if (typeof window.MethylNative.requestOfflineReplyWithMode === "function") {
              window.MethylNative.requestOfflineReplyWithMode(text, fromVoice);
            } else {
              window.MethylNative.requestOfflineReply(text);
            }
            return;
          }
        } catch (_e) {}
      }

      const thinkingRow = appendThinkingBubble();
      startWordStreamer(thinkingRow);

      try {
        const res = await fetch("/api/jobs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: text,
            user_id: currentUser,
            chat_id: activeChatId,
            mode: "chat",
            attachments: attached.map((a) => a.name)
          })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Request failed");
        activeJobId = data.job_id;
        activeChatId = data.chat_id;
        document.getElementById("chatTitlePill").textContent = text.slice(0, 42);
        refreshChatList();
        startJobStream(activeJobId);
      } catch (err) {
        stopJobWatchers();
        const thinking = thinkingRow.querySelector(".thinking-row");
        if (thinking) thinking.style.display = "none";
        thinkingRow.querySelector(".ai-content").textContent = "Error: " + err.message;
        document.getElementById("startBtn").disabled = false;
      }
    }

    async function pollJob() {
      if (!activeJobId) return;
      try {
        const res = await fetch(`/api/jobs/${activeJobId}`);
        if (res.status === 404) {
          stopJobWatchers();
          document.getElementById("startBtn").disabled = false;
          if (currentStreamingBubble) {
            const thinking = currentStreamingBubble.querySelector(".thinking-row");
            if (thinking) thinking.style.display = "none";
            currentStreamingBubble.querySelector(".ai-content").textContent = "Connection reset — please send again.";
          }
          return;
        }
        const data = await res.json();
        await handleJobUpdate(data);
      } catch (err) {
        console.error(err);
      }
    }

    async function triggerAppUpdate() {
      if (typeof window.MethylNative !== "undefined" && typeof window.MethylNative.checkAppUpdate === "function") {
        window.MethylNative.checkAppUpdate();
        return;
      }
      try {
        const res = await fetch("/api/app/version");
        const data = await res.json();
        if (data.apk_available) {
          window.location.href = data.download_url || "/api/app/download";
        } else {
          alert("Methyl App v" + (data.version_name || "2.0") + ": APK build abhi upload nahi hai.");
        }
      } catch (e) {
        alert("Update check error: " + e.message);
      }
    }

    function startVoiceControl() {
      if (typeof window.MethylNative !== "undefined" && typeof window.MethylNative.startVoice === "function") {
        window.MethylNative.startVoice();
        return;
      }
      const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!Rec) {
        alert("Voice input ke liye Android App ya Chrome browser use karein.");
        return;
      }
      const btn = document.getElementById("micBtn");
      const rec = new Rec();
      rec.lang = "en-IN";
      rec.interimResults = false;
      btn.textContent = "⏺";
      rec.onresult = (ev) => {
        const spoken = (ev.results && ev.results[0] && ev.results[0][0]) ? ev.results[0][0].transcript : "";
        if (spoken && spoken.trim()) {
          window.onMethylVoiceText(spoken.trim());
        }
      };
      rec.onend = () => { btn.textContent = "🎤"; };
      rec.onerror = () => { btn.textContent = "🎤"; };
      rec.start();
    }

    window.onMethylVoiceText = function(spokenText) {
      const ta = document.getElementById("prompt");
      if (!ta || !spokenText) return;
      ta.value = spokenText;
      autoGrow(ta);
      window.methylNextInputFromVoice = true;
      sendMessage();
    };

    if (typeof window.MethylNative !== "undefined") {
      const heroEl = document.getElementById("welcomeHero");
      if (heroEl) heroEl.style.display = "none";
    }

    if (window.innerWidth <= 760) {
      const sbInit = document.getElementById("sidebar");
      if (sbInit) sbInit.classList.add("collapsed");
    }

    initAccountSession();
  </script>
</body>
</html>
"""


def _append_log(job_id: str, message: str) -> None:
    clean = message.rstrip("\n")
    print(f"[JOB {job_id}] {clean}", flush=True)
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.logs.append(clean)


def _run_job_thread(job_id: str, req: JobRequest, user_id: str, chat_id: str) -> None:
    with JOBS_LOCK:
        JOBS[job_id].status = "running"
        _persist_job_locked(JOBS[job_id])

    def log(msg: str) -> None:
        _append_log(job_id, msg)

    def set_project_dir(p: Path) -> None:
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id].project_dir = p
                _persist_job_locked(JOBS[job_id])

    def on_stream(text: str) -> None:
        cleaned = clean_gemini_reply(text)
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id].stream_text = cleaned

    def on_attachments(atts: list[dict]) -> None:
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id].output_attachments = list(atts)
                _persist_job_locked(JOBS[job_id])

    log(f"[JOB] Starting mode={req.mode}, user={user_id}, chat={chat_id}")
    try:
        if req.mode == "demo":
            client = DemoTestClient()
            workflow = CodeGenerationWorkflow(
                client=client,  # type: ignore[arg-type]
                config=WorkflowConfig(),
                log_fn=log,
                on_project_dir=set_project_dir,
            )
            project_dir = workflow.run_new_project(req.prompt, project_name_override=req.project_name)
            reply_text = f"Generated demo project in {project_dir.name}."
        elif req.mode == "chat":
            sched_hit = _process_schedule_command(user_id, req.prompt)
            web_hit = None if sched_hit else detect_web_task_intent(req.prompt, user_id=user_id, chat_id=chat_id)
            local_phone_hit = None if (sched_hit or web_hit) else plan_local_phone_actions(req.prompt)
            if web_hit is not None:
                creds = web_hit.get("credentials")
                target_url = web_hit["task"].url if web_hit["mode"] == "resume_login" else web_hit["url"]
                target_inst = web_hit["task"].instruction if web_hit["mode"] == "resume_login" else web_hit["instruction"]
                stored_prompt = redact_credentials(req.prompt, creds[1]) if creds else req.prompt
                web_res = run_web_task(
                    url=target_url,
                    instruction=target_inst,
                    storage=STORAGE,
                    user_id=user_id,
                    chat_id=chat_id,
                    credentials=creds,
                    log_fn=log,
                )
                reply_text = str(web_res.get("reply") or "")
                out_atts = list(web_res.get("attachments") or [])
                if out_atts:
                    on_attachments(out_atts)
                STORAGE.append_message(user_id, chat_id, role="user", content=stored_prompt)
                STORAGE.append_message(
                    user_id,
                    chat_id,
                    role="assistant",
                    content=reply_text,
                    attachments=out_atts or None,
                )
                STORAGE.learn_tokens(user_id, stored_prompt, reply_text)
                if GITHUB_SYNC.enabled:
                    GITHUB_SYNC.sync_chat_async(STORAGE, user_id, chat_id)
                project_dir = STORAGE.files_dir(user_id, chat_id)
            elif sched_hit is not None or local_phone_hit is not None:
                if sched_hit is not None:
                    reply_text = sched_hit["speak"]
                else:
                    reply_text = local_phone_hit["speak"] + " (Phone ke liye queue kar diya hai)"
                    PHONE_HUB.enqueue_plan(user_id, req.prompt, local_phone_hit)
                STORAGE.append_message(user_id, chat_id, role="user", content=req.prompt)
                STORAGE.append_message(user_id, chat_id, role="assistant", content=reply_text)
                STORAGE.learn_tokens(user_id, req.prompt, reply_text)
                if GITHUB_SYNC.enabled:
                    GITHUB_SYNC.sync_chat_async(STORAGE, user_id, chat_id)
                project_dir = STORAGE.files_dir(user_id, chat_id)
            else:
                handled_llm = False
                fast_api = FastGeminiApiClient(on_stream_fn=on_stream)
                if fast_api.enabled:
                    try:
                        workflow = CodeGenerationWorkflow(
                            client=fast_api,  # type: ignore[arg-type]
                            config=WorkflowConfig(),
                            log_fn=log,
                            on_project_dir=set_project_dir,
                        )
                        reply_text, _ = workflow.run_chat_turn(
                            user_id=user_id,
                            chat_id=chat_id,
                            user_message=req.prompt,
                            storage=STORAGE,
                            github_sync=GITHUB_SYNC,
                            attachment_names=req.attachments,
                        )
                        if workflow.last_output_attachments:
                            on_attachments(workflow.last_output_attachments)
                        project_dir = STORAGE.files_dir(user_id, chat_id)
                        handled_llm = True
                    except Exception as api_exc:
                        log(f"[FAST API WARN] {api_exc}, falling back to Online Browser...")

                if not handled_llm:
                    reply_text, _ = BROWSER_WORKER.run_chat_turn(
                        user_id=user_id,
                        chat_id=chat_id,
                        user_message=req.prompt,
                        storage=STORAGE,
                        github_sync=GITHUB_SYNC,
                        log_fn=log,
                        on_project_dir=set_project_dir,
                        on_stream_fn=on_stream,
                        attachment_names=req.attachments,
                        on_attachments=on_attachments,
                    )
                    project_dir = STORAGE.files_dir(user_id, chat_id)
        elif req.mode in ("browser_fast", "browser_persistent", "browser_cdp"):
            project_dir = BROWSER_WORKER.run_project(
                prompt=req.prompt,
                project_name=req.project_name,
                log_fn=log,
                mode=req.mode,
                on_project_dir=set_project_dir,
                on_stream_fn=on_stream,
            )
            reply_text = f"Generated code in {project_dir.name}."
        else:
            raise ValueError(f"Unsupported mode: {req.mode}")

        with JOBS_LOCK:
            JOBS[job_id].project_dir = project_dir
            JOBS[job_id].reply_text = reply_text
            JOBS[job_id].status = "completed"
            _persist_job_locked(JOBS[job_id])
        log("[JOB] Completed successfully.")
    except Exception as exc:
        log(f"[ERROR] {type(exc).__name__}: {exc}")
        tb = traceback.format_exc().strip().splitlines()
        for line in tb[-6:]:
            log(f"[TRACE] {line}")
        safe_err = clean_gemini_reply(str(exc))
        low_err = safe_err.lower()
        if any(k in low_err for k in ("target crashed", "call log:", "targetclosed", "locator.", "stalled with 0 chars")):
            safe_err = "Methyl engine thoda busy ho gaya tha — kripya dubara bhejein!"
        with JOBS_LOCK:
            JOBS[job_id].error = safe_err
            JOBS[job_id].status = "failed"
            _persist_job_locked(JOBS[job_id])


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _resolve_phone_user_id(token: str, fallback_user_id: str, auth_header: str = "") -> str:
    tok = _extract_bearer_token(token, auth_header)
    if tok:
        payload = verify_jwt(tok)
        if payload and payload.get("sub"):
            return sanitize_id(str(payload["sub"]), "default")
    return sanitize_id(fallback_user_id, "default")


def _process_schedule_command(uid: str, cmd: str, tz_offset_minutes: int = 330) -> dict | None:
    parsed = parse_schedule_from_command(cmd, tz_offset_minutes=tz_offset_minutes)
    if not parsed:
        return None
    if parsed["kind"] == "scheduled_task":
        task = save_scheduled_task(STORAGE, uid, parsed["task"])
        if GITHUB_SYNC.enabled:
            GITHUB_SYNC.sync_schedules_async(STORAGE, uid)
        return {"speak": parsed["speak"], "scheduled_task": task, "call_rule": None}
    if parsed["kind"] == "call_rule":
        rule = update_call_rule(STORAGE, uid, parsed["rule"])
        if GITHUB_SYNC.enabled:
            GITHUB_SYNC.sync_schedules_async(STORAGE, uid)
        return {"speak": parsed["speak"], "scheduled_task": None, "call_rule": rule}
    return None


@app.post("/api/phone/command")
def handle_phone_command(
    req: PhoneCommandRequest,
    authorization: str = Header(""),
) -> dict:
    """Convert spoken/typed Hinglish command + phone screen context into executable/scheduled Android actions."""
    cmd = (req.command or "").strip()
    if not cmd:
        raise HTTPException(status_code=400, detail="Command cannot be empty.")

    uid = _resolve_phone_user_id(req.token, req.user_id, authorization)
    sched_hit = _process_schedule_command(uid, cmd, tz_offset_minutes=req.tz_offset_minutes)
    if sched_hit is not None:
        cid = sanitize_id(req.chat_id or "phone_voice", "phone_voice")
        STORAGE.get_or_create_chat(uid, cid, title="Voice Phone Control")
        STORAGE.append_message(uid, cid, role="user", content=cmd)
        STORAGE.append_message(uid, cid, role="assistant", content=sched_hit["speak"])
        STORAGE.learn_tokens(uid, cmd, sched_hit["speak"])
        if GITHUB_SYNC.enabled:
            GITHUB_SYNC.sync_chat_async(STORAGE, uid, cid)
        return {
            "ok": True,
            "user_id": uid,
            "batch_id": "",
            "speak": sched_hit["speak"],
            "requires_confirm": False,
            "actions": [],
            "scheduled_task": sched_hit["scheduled_task"],
            "call_rule": sched_hit["call_rule"],
            "source": "scheduler",
        }

    plan = plan_local_phone_actions(cmd, req.screen_context)

    if plan is None and req.use_ai:
        prompt = build_phone_control_prompt(cmd, req.screen_context)
        raw_reply = ""
        fast_api = FastGeminiApiClient()
        if fast_api.enabled:
            try:
                raw_reply = fast_api.ask(prompt)
            except Exception:
                raw_reply = ""
        elif BROWSER_WORKER._client is not None:
            try:
                raw_reply = BROWSER_WORKER._submit(lambda: BROWSER_WORKER._client.ask(prompt))
            except Exception:
                raw_reply = ""
        if raw_reply:
            plan = parse_llm_phone_plan(raw_reply, cmd)

    if plan is None:
        plan = {
            "speak": "Samajh gaya, aap aur detail batayein ya 'WhatsApp kholo', 'Torch on' jaisa bolein.",
            "actions": [],
            "requires_confirm": False,
            "source": "fallback",
        }

    # Persist phone command + spoken reply into user's isolated library + TokenBrain + GitHub
    cid = sanitize_id(req.chat_id or "phone_voice", "phone_voice")
    STORAGE.get_or_create_chat(uid, cid, title="Voice Phone Control")
    STORAGE.append_message(uid, cid, role="user", content=cmd)
    STORAGE.append_message(uid, cid, role="assistant", content=plan["speak"])
    STORAGE.learn_tokens(uid, cmd, plan["speak"])
    if GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_chat_async(STORAGE, uid, cid)

    batch_id = ""
    if req.auto_queue and plan.get("actions"):
        batch_id = PHONE_HUB.enqueue_plan(uid, cmd, plan)

    return {
        "ok": True,
        "user_id": uid,
        "batch_id": batch_id,
        "speak": plan["speak"],
        "requires_confirm": bool(plan.get("requires_confirm", False)),
        "actions": list(plan.get("actions") or []),
        "source": plan.get("source", "local"),
    }


@app.get("/api/phone/poll")
def poll_phone_actions(
    token: str = Query(""),
    user_id: str = Query("default"),
    device_name: str = Query(""),
    active_app: str = Query(""),
    authorization: str = Header(""),
) -> dict:
    """Android companion app polls pending actions and reports active screen app."""
    uid = _resolve_phone_user_id(token, user_id, authorization)
    batches = PHONE_HUB.poll_actions(uid, device_name=device_name, active_app=active_app)
    return {"user_id": uid, "batches": batches}


@app.post("/api/phone/ack")
def ack_phone_actions(
    req: PhoneAckRequest,
    authorization: str = Header(""),
) -> dict:
    uid = _resolve_phone_user_id(req.token, req.user_id, authorization)
    PHONE_HUB.ack_result(
        uid,
        {"batch_id": req.batch_id, "ok": req.ok, "detail": req.detail, "active_app": req.active_app},
    )
    return {"ok": True, "user_id": uid}


@app.get("/api/phone/status")
def get_phone_status(
    token: str = Query(""),
    user_id: str = Query("default"),
    authorization: str = Header(""),
) -> dict:
    uid = _resolve_phone_user_id(token, user_id, authorization)
    return {"user_id": uid, **PHONE_HUB.status(uid)}


@app.get("/api/phone/schedules")
def list_phone_schedules(
    token: str = Query(""),
    user_id: str = Query("default"),
    authorization: str = Header(""),
) -> dict:
    """Return user's GitHub-backed schedules & incoming call auto-answer rules for offline local sync."""
    uid = _resolve_phone_user_id(token, user_id, authorization)
    _ensure_user_restored_once(uid)
    return load_user_schedules(STORAGE, uid)


@app.get("/api/phone/offline-pack")
def get_phone_offline_pack(
    token: str = Query(""),
    user_id: str = Query("default"),
    authorization: str = Header(""),
) -> dict:
    """Bundle schedules + learned TokenBrain JSON so Android app works offline with zero internet."""
    uid = _resolve_phone_user_id(token, user_id, authorization)
    _ensure_user_restored_once(uid)
    tb_data: dict = {}
    tb_path = STORAGE.token_brain_path(uid)
    if tb_path.is_file():
        try:
            tb_data = json.loads(tb_path.read_text(encoding="utf-8"))
        except Exception:
            tb_data = {}
    recent_memory: list[dict] = []
    for chat_info in STORAGE.list_chats(uid)[:3]:
        c_data = STORAGE.get_chat(uid, chat_info.get("chat_id", ""))
        if c_data and c_data.get("messages"):
            for m in c_data["messages"][-8:]:
                txt = str(m.get("content") or "").strip()
                if txt:
                    recent_memory.append({"role": m.get("role", "user"), "content": txt[:260]})
    return {
        "user_id": uid,
        "schedules": load_user_schedules(STORAGE, uid),
        "token_brain": tb_data,
        "recent_memory": recent_memory[-16:],
    }


@app.post("/api/phone/schedules/ack")
def ack_phone_schedule(
    req: ScheduleAckRequest,
    authorization: str = Header(""),
) -> dict:
    uid = _resolve_phone_user_id(req.token, req.user_id, authorization)
    updated = mark_schedule_executed(
        STORAGE,
        uid,
        req.task_id,
        ok=req.ok,
        detail=req.detail,
        offline=req.executed_offline,
    )
    if updated and GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_schedules_async(STORAGE, uid)
    return {"ok": True, "updated": updated, "user_id": uid}


@app.post("/api/phone/sync-data")
def sync_phone_data(
    req: PhoneSyncDataRequest,
    authorization: str = Header(""),
) -> dict:
    """Bidirectional data-only sync: receive phone offline chats/schedules and push back latest memory."""
    uid = _resolve_phone_user_id(req.token, req.user_id, authorization)
    cid = sanitize_id(req.chat_id, "offline_sync")
    turns_saved = 0
    schedules_saved = 0

    if req.turns:
        STORAGE.get_or_create_chat(uid, cid, title="Methyl On-Device Memory")
        last_user_text = ""
        for t in req.turns:
            role = "assistant" if str(t.get("role", "")).lower() == "assistant" else "user"
            content = str(t.get("content", "")).strip()
            if not content:
                continue
            STORAGE.append_message(uid, cid, role=role, content=content)
            turns_saved += 1
            if role == "user":
                last_user_text = content
            elif role == "assistant" and last_user_text:
                STORAGE.learn_tokens(uid, last_user_text, content)
                last_user_text = ""
        if GITHUB_SYNC.enabled and turns_saved > 0:
            GITHUB_SYNC.sync_chat_async(STORAGE, uid, cid)

    for item in req.schedules:
        if isinstance(item.get("task"), dict):
            save_scheduled_task(STORAGE, uid, item["task"])
            schedules_saved += 1
        if isinstance(item.get("call_rule"), dict):
            update_call_rule(STORAGE, uid, item["call_rule"])
            schedules_saved += 1
    if schedules_saved > 0 and GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_schedules_async(STORAGE, uid)

    pack = get_phone_offline_pack(token=req.token, user_id=uid, authorization=authorization)
    return {
        "ok": True,
        "synced_turns": turns_saved,
        "synced_schedules": schedules_saved,
        **pack,
    }


APP_LATEST_VERSION_CODE = int(os.environ.get("METHYL_APK_VERSION_CODE", "7"))
APP_LATEST_VERSION_NAME = os.environ.get("METHYL_APK_VERSION_NAME", "7.0").strip() or "7.0"
APP_APK_LOCAL_PATH = Path(__file__).resolve().parent / "android_app" / "app" / "build" / "outputs" / "apk" / "debug" / "Methyl.apk"


@app.get("/api/app/version")
def get_app_version() -> dict:
    external_url = os.environ.get("METHYL_APK_URL", "").strip()
    available = bool(external_url) or APP_APK_LOCAL_PATH.is_file()
    return {
        "version_code": APP_LATEST_VERSION_CODE,
        "version_name": APP_LATEST_VERSION_NAME,
        "apk_available": available,
        "download_url": external_url or "/api/app/download",
        "release_notes": "100% On-Device Methyl Brain + Universal Actions + Background Data Sync & Self-Updater",
    }


@app.get("/api/app/download")
def download_latest_apk():
    external_url = os.environ.get("METHYL_APK_URL", "").strip()
    if external_url:
        return RedirectResponse(external_url)
    if APP_APK_LOCAL_PATH.is_file():
        return FileResponse(
            APP_APK_LOCAL_PATH,
            media_type="application/vnd.android.package-archive",
            filename="Methyl.apk",
        )
    raise HTTPException(status_code=404, detail="Methyl.apk is not present on server yet.")


@app.delete("/api/phone/schedules/{task_id}")
def delete_phone_schedule(
    task_id: str,
    token: str = Query(""),
    user_id: str = Query("default"),
    authorization: str = Header(""),
) -> dict:
    uid = _resolve_phone_user_id(token, user_id, authorization)
    removed = cancel_scheduled_task(STORAGE, uid, task_id)
    if removed and GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_schedules_async(STORAGE, uid)
    return {"ok": True, "removed": removed, "user_id": uid}


def _ensure_account_record(user_id: str, recovery_key: str | None = None) -> dict:
    uid = sanitize_id(user_id, "default")
    acc = STORAGE.get_account(uid)
    if acc is None and GITHUB_SYNC.enabled:
        try:
            GITHUB_SYNC.restore_user_data(STORAGE, uid)
            acc = STORAGE.get_account(uid)
        except Exception:
            pass
    if acc is None or not acc.get("recovery_key"):
        rk = recovery_key or secrets.token_urlsafe(12)
        acc = STORAGE.save_account(uid, {"recovery_key": rk})
        if GITHUB_SYNC.enabled:
            GITHUB_SYNC.sync_account_async(STORAGE, uid)
    return acc


def _extract_bearer_token(explicit_token: str, auth_header: str) -> str:
    tok = (explicit_token or "").strip()
    if tok:
        return tok
    hdr = (auth_header or "").strip()
    if hdr.lower().startswith("bearer "):
        return hdr[7:].strip()
    return ""


@app.post("/api/account/session")
def get_or_create_account_session(
    req: AccountSessionRequest,
    authorization: str = Header(""),
) -> dict:
    """Return active verified JWT account session or auto-create a fresh isolated user + QR pass."""
    tok = _extract_bearer_token(req.token, authorization) if not req.force_new else ""
    if tok:
        payload = verify_jwt(tok)
        if payload and payload.get("sub"):
            uid = sanitize_id(str(payload["sub"]), "default")
            _ensure_user_restored_once(uid)
            rk_hint = str(payload.get("rk") or "").strip() or None
            acc = _ensure_account_record(uid, rk_hint)
            qr_payload = make_qr_payload(uid, acc["recovery_key"])
            return {
                "authenticated": True,
                "is_new": False,
                "user_id": uid,
                "token": tok,
                "qr_payload": qr_payload,
                "qr_url": f"/api/account/qr?token={urllib.parse.quote(tok)}",
            }

    # Optional smooth upgrade for legacy local user_id already present before QR rollout
    legacy_uid = sanitize_id(req.legacy_user_id, "") if (req.legacy_user_id and not req.force_new) else ""
    if legacy_uid:
        _ensure_user_restored_once(legacy_uid)
    if legacy_uid and (STORAGE.list_chats(legacy_uid) or STORAGE.get_account(legacy_uid) is not None):
        has_existing = bool(STORAGE.list_chats(legacy_uid))
        acc = _ensure_account_record(legacy_uid)
        new_tok = issue_jwt(legacy_uid, acc["recovery_key"])
        return {
            "authenticated": True,
            "is_new": not has_existing,
            "user_id": legacy_uid,
            "token": new_tok,
            "qr_payload": make_qr_payload(legacy_uid, acc["recovery_key"]),
            "qr_url": f"/api/account/qr?token={urllib.parse.quote(new_tok)}",
        }

    # First-time visitor: auto-generate isolated user ID + JWT + recovery QR
    uid = f"u_{secrets.token_hex(4)}"
    while STORAGE.user_dir(uid).exists():
        uid = f"u_{secrets.token_hex(4)}"
    rk = secrets.token_urlsafe(12)
    acc = STORAGE.save_account(uid, {"recovery_key": rk})
    if GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_account_async(STORAGE, uid)
    new_tok = issue_jwt(uid, acc["recovery_key"])
    return {
        "authenticated": True,
        "is_new": True,
        "user_id": uid,
        "token": new_tok,
        "qr_payload": make_qr_payload(uid, acc["recovery_key"]),
        "qr_url": f"/api/account/qr?token={urllib.parse.quote(new_tok)}",
    }


@app.get("/api/account/qr")
def download_account_qr(
    token: str = Query(""),
    download: int = Query(0),
    authorization: str = Header(""),
) -> Response:
    """Render and return the user's colorful Methyl-themed QR Pass PNG."""
    tok = _extract_bearer_token(token, authorization)
    payload = verify_jwt(tok)
    if not payload or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Invalid or missing session token.")
    uid = sanitize_id(str(payload["sub"]), "default")
    rk_hint = str(payload.get("rk") or "").strip() or None
    acc = _ensure_account_record(uid, rk_hint)
    qr_payload = make_qr_payload(uid, acc["recovery_key"])
    png_bytes = generate_methyl_qr_card_png(uid, qr_payload)
    disp = "attachment" if download else "inline"
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": f'{disp}; filename="methyl_account_{uid}.png"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/account/qr/login")
async def login_with_qr_image(
    file: UploadFile = File(...),
    qr_text: str = Form(""),
) -> dict:
    """Read an uploaded Methyl QR image, restore user history from GitHub, and issue a new JWT."""
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded QR file empty hai.")
    decoded = decode_methyl_qr_from_bytes(raw_bytes) or (qr_text or "").strip()
    parsed = parse_qr_payload(decoded or "")
    if parsed is None:
        raise HTTPException(
            status_code=400,
            detail="Valid Methyl Account QR image nahi padha ja saka. Kripya apna downloaded Methyl QR PNG upload karein.",
        )

    uid, rk, hmac_valid = parsed
    if GITHUB_SYNC.enabled:
        try:
            GITHUB_SYNC.restore_user_data(STORAGE, uid)
        except Exception:
            pass

    acc = STORAGE.get_account(uid)
    stored_rk = str((acc or {}).get("recovery_key") or "")
    rk_matches_account = bool(stored_rk) and hmac.compare_digest(stored_rk, rk)

    if not rk_matches_account and not hmac_valid:
        raise HTTPException(status_code=401, detail="QR verification failed — ye valid account QR nahi hai.")

    if acc is None and hmac_valid:
        acc = STORAGE.save_account(uid, {"recovery_key": rk})
        if GITHUB_SYNC.enabled:
            GITHUB_SYNC.sync_account_async(STORAGE, uid)

    new_tok = issue_jwt(uid, rk)
    return {
        "ok": True,
        "user_id": uid,
        "token": new_tok,
        "chats": STORAGE.list_chats(uid),
        "qr_url": f"/api/account/qr?token={urllib.parse.quote(new_tok)}",
    }


@app.post("/api/server/restart")
def restart_server() -> dict[str, bool]:
    def _do_restart() -> None:
        try:
            BROWSER_WORKER.close_browser()
        except Exception:
            pass
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Timer(0.25, _do_restart).start()
    return {"restarting": True}


@app.get("/debug/screenshot")
def debug_screenshot() -> Response:
    shot_path = Path("/tmp/opera_methyl_last.png")
    if not shot_path.exists():
        raise HTTPException(status_code=404, detail="No browser screenshot captured yet.")
    return Response(content=shot_path.read_bytes(), media_type="image/png")


@app.get("/api/auth/status")
def auth_status() -> dict:
    has_api = bool(load_runtime_api_key())
    cookies = load_saved_google_cookies()
    has_cookies = bool(cookies)
    mode = "api_fast_lane" if has_api else ("google_session" if has_cookies else "guest_auto")
    return {
        "has_api_key": has_api,
        "has_cookies": has_cookies,
        "cookie_count": len(cookies),
        "mode": mode,
    }


@app.post("/api/auth/api-key")
def save_auth_api_key(req: AuthApiKeyRequest) -> dict:
    key = (req.api_key or "").strip()
    if len(key) < 12:
        raise HTTPException(status_code=400, detail="Invalid Gemini API key.")
    data = _load_runtime_auth()
    data["api_key"] = key
    _save_runtime_auth(data)
    return {"saved": True, "mode": "api_fast_lane"}


@app.post("/api/auth/cookies")
def save_auth_cookies(req: AuthCookiesRequest) -> dict:
    try:
        parsed = json.loads((req.cookies_json or "").strip())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc}") from exc
    if not isinstance(parsed, list) or not parsed:
        raise HTTPException(status_code=400, detail="Expected a non-empty JSON array of cookies.")
    data = _load_runtime_auth()
    data["cookies"] = parsed
    _save_runtime_auth(data)
    live = {"applied_live": False, "logged_in": False}
    try:
        live = BROWSER_WORKER.apply_cookies(parsed)
    except Exception:
        pass
    return {"saved": True, "cookie_count": len(load_saved_google_cookies()), **live}


@app.post("/api/auth/logout")
def logout_runtime_auth() -> dict:
    if RUNTIME_AUTH_FILE.exists():
        RUNTIME_AUTH_FILE.unlink()
    try:
        BROWSER_WORKER.close_browser()
    except Exception:
        pass
    return {"cleared": True}


@app.get("/api/sync/status")
def github_sync_status() -> dict:
    return {
        "enabled": GITHUB_SYNC.enabled,
        "repo": GITHUB_SYNC.repo,
        "last_error": GITHUB_SYNC.last_error,
    }


@app.post("/api/sync/config")
def configure_github_sync(req: GitHubSyncConfigRequest) -> dict:
    tok = (req.token or "").strip()
    repo = (req.repo or GITHUB_SYNC.repo).strip()
    if len(tok) < 10 or "/" not in repo:
        raise HTTPException(status_code=400, detail="Valid GitHub token and owner/repo are required.")
    GITHUB_SYNC.configure(tok, repo)
    check = GITHUB_SYNC.verify_connection()
    if not check.get("ok"):
        raise HTTPException(status_code=400, detail=check.get("error") or "GitHub authentication failed.")
    data = _load_runtime_auth()
    data["github_token"] = tok
    data["github_repo"] = repo
    _save_runtime_auth(data)
    uid = sanitize_id(req.user_id, "default")
    sync_res = GITHUB_SYNC.sync_user_data(STORAGE, uid)
    return {"saved": True, "repo": repo, **sync_res}


@app.post("/api/sync/now")
def trigger_github_sync_now(user_id: str = Query("default")) -> dict:
    if not GITHUB_SYNC.enabled:
        raise HTTPException(status_code=400, detail="GITHUB_TOKEN not configured.")
    uid = sanitize_id(user_id, "default")
    res = GITHUB_SYNC.sync_user_data(STORAGE, uid)
    if res.get("errors"):
        raise HTTPException(status_code=502, detail="; ".join(res["errors"]))
    return {"ok": True, "repo": GITHUB_SYNC.repo, **res}


@app.get("/api/chats")
def list_user_chats(user_id: str = Query("default")) -> dict:
    uid = sanitize_id(user_id, "default")
    _ensure_user_restored_once(uid)
    return {
        "user_id": uid,
        "github_sync": GITHUB_SYNC.enabled,
        "chats": STORAGE.list_chats(uid),
    }


@app.get("/api/training/clusters")
def get_training_clusters(user_id: str = Query("")) -> dict:
    """Return clustered AI training manifest (per-user if user_id provided, else global corpus)."""
    uid = sanitize_id(user_id, "") if user_id.strip() else ""
    if uid:
        _ensure_user_restored_once(uid)
    manifest = STORAGE.get_training_manifest(uid or None)
    return {"user_id": uid or "global", **manifest}


@app.get("/api/training/auto/status")
def get_auto_training_status() -> dict:
    """Return 24/7 autonomous training status, sample counts, and milestone ETA."""
    return AUTO_TRAINER.status()


@app.post("/api/training/auto/start")
def start_auto_training() -> dict:
    AUTO_TRAINER.start()
    return {"ok": True, **AUTO_TRAINER.status()}


@app.post("/api/training/auto/stop")
def stop_auto_training() -> dict:
    AUTO_TRAINER.stop()
    return {"ok": True, **AUTO_TRAINER.status()}


@app.api_route("/api/training/auto/tick", methods=["GET", "POST"])
def tick_auto_training(allow_browser: int = Query(1), background: int = Query(0)) -> dict:
    """Trigger one autonomous consolidation + curriculum distillation step immediately (or async for cron pingers)."""
    if background:
        threading.Thread(
            target=lambda: AUTO_TRAINER.run_cycle(
                allow_browser=bool(allow_browser),
                sync_github=True,
                force_browser=bool(allow_browser),
            ),
            daemon=True,
        ).start()
        return {"ok": True, "queued": True}
    return AUTO_TRAINER.run_cycle(allow_browser=bool(allow_browser), sync_github=True, force_browser=bool(allow_browser))


@app.post("/api/training/auto/reset-zero")
def reset_auto_training_to_zero() -> dict:
    """Reset the standalone LLM checkpoint and training corpus back to 0% while keeping user chats."""
    return AUTO_TRAINER.reset_from_zero()


@app.get("/api/training/llm/progress")
def get_llm_training_progress() -> dict:
    """Return 0% -> 100% neural LLM checkpoint progress, loss curve, vocab merges & clusters."""
    from methyl_llm import MethylTransformerLLM

    llm = MethylTransformerLLM.load_checkpoint(STORAGE.training_corpus_dir)
    return llm.progress_summary()


@app.get("/api/chats/{chat_id}")
def get_user_chat(chat_id: str, user_id: str = Query("default")) -> dict:
    uid = sanitize_id(user_id, "default")
    _ensure_user_restored_once(uid)
    chat = STORAGE.get_chat(uid, chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return {
        **chat,
        "files": STORAGE.list_project_files(uid, chat_id),
    }


@app.get("/api/chats/{chat_id}/file")
def read_chat_project_file(
    chat_id: str,
    user_id: str = Query("default"),
    path: str = Query(...),
) -> dict[str, str]:
    uid = sanitize_id(user_id, "default")
    try:
        content = STORAGE.read_project_file(uid, chat_id, path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if content is None:
        raise HTTPException(status_code=404, detail="File not found")
    return {"path": path, "content": content}


@app.get("/api/chats/{chat_id}/download")
def download_chat_zip(chat_id: str, user_id: str = Query("default")) -> StreamingResponse:
    uid = sanitize_id(user_id, "default")
    fdir = STORAGE.files_dir(uid, chat_id)
    if not fdir.is_dir():
        raise HTTPException(status_code=404, detail="Project not found")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(fdir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=str(file_path.relative_to(fdir)))
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="methyl_{chat_id}.zip"'},
    )


MAX_UPLOAD_BYTES = 12 * 1024 * 1024


@app.post("/api/chats/{chat_id}/upload")
async def upload_chat_attachments(
    chat_id: str,
    user_id: str = Form("default"),
    files: list[UploadFile] = File(...),
) -> dict:
    uid = sanitize_id(user_id, "default")
    cid = sanitize_id(chat_id, "chat")
    STORAGE.get_or_create_chat(uid, cid, title="Attachment Chat")
    saved: list[dict] = []
    for up in files:
        raw_bytes = await up.read()
        if not raw_bytes:
            continue
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{up.filename} exceeds 12MB limit.")
        rec = STORAGE.save_attachment(uid, cid, up.filename or "upload.bin", raw_bytes, source="upload")
        rec["url"] = (
            f"/api/chats/{urllib.parse.quote(cid)}/attachment"
            f"?user_id={urllib.parse.quote(uid)}&path={urllib.parse.quote(rec['name'])}"
        )
        saved.append(rec)
    if saved and GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_chat_async(STORAGE, uid, cid)
    return {"chat_id": cid, "attachments": saved}


@app.get("/api/chats/{chat_id}/attachment")
def read_chat_attachment(
    chat_id: str,
    user_id: str = Query("default"),
    path: str = Query(...),
) -> Response:
    uid = sanitize_id(user_id, "default")
    cid = sanitize_id(chat_id, "chat")
    try:
        target = STORAGE.resolve_attachment_path(uid, cid, path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if target is None:
        raise HTTPException(status_code=404, detail="Attachment not found")

    mime = guess_mime_type(target.name)
    # Serve HTML/SVG as attachment to prevent stored script execution on same origin
    disposition = "attachment" if target.suffix.lower() in (".html", ".htm", ".svg") else "inline"
    return Response(
        content=target.read_bytes(),
        media_type=mime,
        headers={"Content-Disposition": f'{disposition}; filename="{target.name}"'},
    )


@app.post("/api/chats/{chat_id}/save-edited-image")
def save_studio_edited_image(chat_id: str, req: SaveEditedImageRequest) -> dict:
    uid = sanitize_id(req.user_id, "default")
    cid = sanitize_id(chat_id, "chat")
    raw_url = (req.data_url or "").strip()
    if "," not in raw_url or not raw_url.startswith("data:image/"):
        raise HTTPException(status_code=400, detail="Invalid image data URL.")
    b64_part = raw_url.split(",", 1)[1]
    try:
        img_bytes = base64.b64decode(b64_part)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid base64 image payload.") from exc
    if len(img_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Edited image exceeds 12MB limit.")
    STORAGE.get_or_create_chat(uid, cid, title="Photo Studio")
    rec = STORAGE.save_attachment(uid, cid, req.filename or "studio_edit.png", img_bytes, source="studio")
    rec["url"] = (
        f"/api/chats/{urllib.parse.quote(cid)}/attachment"
        f"?user_id={urllib.parse.quote(uid)}&path={urllib.parse.quote(rec['name'])}"
    )
    if GITHUB_SYNC.enabled:
        GITHUB_SYNC.sync_chat_async(STORAGE, uid, cid)
    return {"chat_id": cid, "attachment": rec}


@app.post("/api/jobs")
def create_job(req: JobRequest) -> dict[str, str]:
    prompt_text = (req.prompt or "").strip()
    if not prompt_text and not req.attachments:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")
    if not prompt_text and req.attachments:
        prompt_text = "Is attached photo/document ko padhkar aur samajhkar batao."
        req.prompt = prompt_text
    uid = sanitize_id(req.user_id, "default")
    _ensure_user_restored_once(uid)
    cid = sanitize_id(req.chat_id or uuid.uuid4().hex[:10], "chat")
    if req.mode == "chat":
        STORAGE.get_or_create_chat(uid, cid, title=prompt_text[:52])

    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = JobState(job_id=job_id, user_id=uid, chat_id=cid)
        _persist_job_locked(JOBS[job_id])

    thread = threading.Thread(target=_run_job_thread, args=(job_id, req, uid, cid), daemon=True)
    thread.start()
    return {"job_id": job_id, "chat_id": cid}


def _job_snapshot(job: JobState) -> dict:
    files: list[str] = []
    if job.project_dir and job.project_dir.exists():
        files = sorted(
            str(p.relative_to(job.project_dir))
            for p in job.project_dir.rglob("*")
            if p.is_file() and p.name != ".gemini_manifest.json"
        )
    return {
        "job_id": job.job_id,
        "chat_id": job.chat_id,
        "status": job.status,
        "logs": list(job.logs),
        "stream_text": job.stream_text,
        "reply_text": job.reply_text,
        "output_attachments": list(job.output_attachments),
        "error": job.error,
        "files": files,
    }


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = _get_job_or_load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_snapshot(job)


@app.get("/api/jobs/{job_id}/stream")
async def stream_job_events(job_id: str) -> StreamingResponse:
    """Real-time Server-Sent Events stream pushing partial text & completion immediately."""
    if _get_job_or_load(job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")

    async def _gen():
        last_sig = None
        while True:
            job = _get_job_or_load(job_id)
            if job is None:
                yield "data: {}\n\n"
                break
            snap = _job_snapshot(job)
            sig = (snap["status"], len(snap["stream_text"]), len(snap["reply_text"]), len(snap["output_attachments"]))
            if sig != last_sig:
                last_sig = sig
                yield f"data: {json.dumps(snap, ensure_ascii=False)}\n\n"
            if snap["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(0.04)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/jobs/{job_id}/file")
def read_generated_file(job_id: str, path: str = Query(...)) -> dict[str, str]:
    job = _get_job_or_load(job_id)
    if job is None or job.project_dir is None:
        raise HTTPException(status_code=404, detail="Project not ready")
    project_dir = job.project_dir

    try:
        target = resolve_safe_path(project_dir, path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return {"path": path, "content": target.read_text(encoding="utf-8", errors="replace")}


@app.get("/api/jobs/{job_id}/download")
def download_zip(job_id: str) -> StreamingResponse:
    job = _get_job_or_load(job_id)
    if job is None or job.project_dir is None:
        raise HTTPException(status_code=404, detail="Project not ready")
    project_dir = job.project_dir

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(project_dir.rglob("*")):
            if file_path.is_file() and file_path.name != ".gemini_manifest.json":
                zf.write(file_path, arcname=str(file_path.relative_to(project_dir)))
    buf.seek(0)
    filename = f"{project_dir.name}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
