"""Methyl AI Web UI — clean ChatGPT/Gemini conversational workspace with memory & GitHub sync."""

from __future__ import annotations

import io
import json
import os
import signal
import threading
import traceback
import uuid
import zipfile
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from api_client import DemoTestClient
from browser_worker import BrowserWorker
from code_utils import resolve_safe_path
from config import WorkflowConfig
from github_sync import GitHubRepoSync
from storage import UserProjectStorage, sanitize_id
from workflow import CodeGenerationWorkflow


BROWSER_WORKER = BrowserWorker()
STORAGE = UserProjectStorage()
GITHUB_SYNC = GitHubRepoSync()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if os.getenv("RENDER") or os.getenv("HEADLESS", "").lower() in ("1", "true", "yes"):
        threading.Thread(target=BROWSER_WORKER.warmup, daemon=True).start()
    yield


app = FastAPI(title="Methyl — AI Code Studio", version="1.0.0", lifespan=_lifespan)


class JobRequest(BaseModel):
    prompt: str
    user_id: str = "default"
    chat_id: str | None = None
    project_name: str | None = None
    mode: str = "chat"  # chat | demo | browser_fast | browser_persistent | browser_cdp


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
    .history-list { display: flex; flex-direction: column; gap: 6px; overflow-y: auto; flex: 1; }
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
      .starter-grid { grid-template-columns: 1fr; }
      .sidebar { position: fixed; left: 14px; top: 76px; bottom: 14px; z-index: 40; }
      .chat-title-pill { display: none; }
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

    /* Gemini-style Thinking Shimmer */
    .thinking-row {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-size: 0.92rem;
      color: #c4b5fd;
      font-weight: 600;
    }
    .sparkle {
      display: inline-block;
      font-size: 1.15rem;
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
    .ai-prose { font-size: 0.94rem; line-height: 1.6; white-space: pre-wrap; word-break: break-word; }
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

    /* Composer */
    .composer-wrap { padding: 8px 18px 16px; }
    .composer {
      max-width: 860px;
      margin: 0 auto;
      background: var(--bg-input);
      border: 1px solid var(--border-glow);
      border-radius: 16px;
      padding: 10px 14px;
      box-shadow: 0 0 22px rgba(139, 92, 246, 0.18);
      display: flex;
      align-items: flex-end;
      gap: 10px;
    }
    .composer textarea {
      flex: 1;
      background: transparent;
      border: none;
      color: var(--text);
      font-size: 0.96rem;
      font-family: inherit;
      resize: none;
      min-height: 26px;
      max-height: 170px;
      outline: none;
      line-height: 1.45;
      padding: 4px 0;
    }
    .send-btn {
      background: var(--grad);
      color: #fff;
      border: none;
      border-radius: 11px;
      padding: 9px 18px;
      font-weight: 700;
      font-size: 0.9rem;
      cursor: pointer;
      flex-shrink: 0;
      box-shadow: 0 0 18px rgba(236, 72, 153, 0.35);
    }
    .send-btn:disabled { opacity: 0.5; cursor: not-allowed; }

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
      <button class="pill" onclick="switchUser()" title="Switch User Profile">👤 <span id="userLabel">default</span></button>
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

      <div class="sync-card">
        <span id="syncStatus">Storage: Local</span>
        <span style="color:#a78bfa;">Unified Memory ✓</span>
      </div>
    </aside>

    <main class="chat-main">
      <div id="chatScroll" class="chat-scroll">
        <div id="welcomeHero" class="hero">
          <h1 class="hero-title">Hello, I'm Methyl</h1>
          <div class="hero-sub">
            Insaan ki tarah baat karein ya koi bhi colorful code banwayein — poori chat memory aur ek hi project folder ke saath.
          </div>
          <div class="starter-grid">
            <div class="starter-card" onclick="useStarter('Hi Methyl! Kaise ho?')">
              <strong>Friendly Chat</strong>
              <span>Baat cheet karein ya koi bhi sawal poochein</span>
            </div>
            <div class="starter-card" onclick="useStarter('Ek colorful neon dark login page bnao HTML me smooth animations ke saath')">
              <strong>Colorful Login UI</strong>
              <span>Neon dark HTML/CSS/JS login + animations</span>
            </div>
            <div class="starter-card" onclick="useStarter('Bermuda Triangle ke rahasya par ek After-Effects style zoom-in zoom-out animated Hindi story video HTML canvas me bnao')">
              <strong>After-Effects Video Canvas</strong>
              <span>Zoom-in/out kinetic Hindi story scene in HTML</span>
            </div>
            <div class="starter-card" onclick="useStarter('Maine abhi tak is chat me kya bola aur kaunse project par baat chal rahi hai?')">
              <strong>Test Memory</strong>
              <span>Check karein ki Methyl ko pichli baatein yaad hain</span>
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
        <div class="composer">
          <textarea
            id="prompt"
            rows="1"
            placeholder="Message Methyl... (Enter to send, Shift+Enter for new line)"
            oninput="autoGrow(this)"
            onkeydown="handleComposerKey(event)"
          ></textarea>
          <button id="startBtn" class="send-btn" onclick="sendMessage()">Send ✨</button>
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

  <script>
    let currentUser = localStorage.getItem("methyl_user") || "akash";
    let activeChatId = null;
    let activeJobId = null;
    let pollTimer = null;
    let wordTimer = null;
    let targetStreamText = "";
    let displayedWords = 0;
    let currentStreamingBubble = null;
    let projectFilesCache = {};
    let activeHtmlFile = null;

    document.getElementById("userLabel").textContent = currentUser;

    function toggleSidebar() {
      document.getElementById("sidebar").classList.toggle("collapsed");
    }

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

    function switchUser() {
      const next = prompt("Apna User ID / Name likhein (aapka saara data isi user me save hoga):", currentUser);
      if (next && next.trim()) {
        currentUser = next.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_");
        localStorage.setItem("methyl_user", currentUser);
        document.getElementById("userLabel").textContent = currentUser;
        newChat();
        refreshChatList();
      }
    }

    function escapeHtml(str) {
      return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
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
          const div = document.createElement("div");
          div.className = "ai-prose";
          div.textContent = clean;
          containerEl.appendChild(div);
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

    function appendMessageBubble(role, content, timestamp = "") {
      document.getElementById("welcomeHero").style.display = "none";
      const scroll = document.getElementById("chatScroll");

      const row = document.createElement("div");
      row.className = "msg-row" + (role === "user" ? " user" : "");

      if (role === "user") {
        const meta = timestamp ? `<div class="msg-meta">${escapeHtml(timestamp)}</div>` : "";
        row.innerHTML = `<div class="bubble-user"><div class="user-text">${escapeHtml(content)}</div>${meta}</div>`;
      } else {
        row.innerHTML = `
          <div class="avatar">M</div>
          <div class="bubble-ai">
            <div class="ai-content"></div>
            ${timestamp ? `<div class="msg-meta">${escapeHtml(timestamp)}</div>` : ""}
          </div>`;
        renderFormattedReply(content, row.querySelector(".ai-content"));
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
            <span>Methyl is thinking</span>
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
        const step = Math.max(4, Math.ceil((words.length - displayedWords) / 4));
        displayedWords = Math.min(words.length, displayedWords + step);
        const slice = words.slice(0, displayedWords).join("");

        const thinking = currentStreamingBubble.querySelector(".thinking-row");
        if (thinking) thinking.style.display = "none";

        const contentEl = currentStreamingBubble.querySelector(".ai-content");
        renderFormattedReply(slice, contentEl);
        const scroll = document.getElementById("chatScroll");
        scroll.scrollTop = scroll.scrollHeight;
      }, 15);
    }

    async function refreshChatList() {
      try {
        const res = await fetch(`/api/chats?user_id=${encodeURIComponent(currentUser)}`);
        const data = await res.json();
        const syncEl = document.getElementById("syncStatus");
        syncEl.textContent = data.github_sync ? "GitHub Auto-Sync: ON ✓" : "Storage: Local Repo";

        const list = document.getElementById("historyList");
        list.innerHTML = "";
        (data.chats || []).forEach((chat) => {
          const btn = document.createElement("button");
          btn.className = "hist-item" + (chat.chat_id === activeChatId ? " active" : "");
          btn.textContent = chat.title || "New Chat";
          btn.onclick = () => loadChat(chat.chat_id);
          list.appendChild(btn);
        });
      } catch (e) {
        console.error(e);
      }
    }

    function newChat() {
      if (pollTimer) clearInterval(pollTimer);
      if (wordTimer) clearInterval(wordTimer);
      activeChatId = null;
      activeJobId = null;
      projectFilesCache = {};
      activeHtmlFile = null;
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
      if (pollTimer) clearInterval(pollTimer);
      if (wordTimer) clearInterval(wordTimer);
      activeChatId = chatId;
      const scroll = document.getElementById("chatScroll");
      scroll.querySelectorAll(".msg-row").forEach((n) => n.remove());

      const res = await fetch(`/api/chats/${chatId}?user_id=${encodeURIComponent(currentUser)}`);
      if (!res.ok) return;
      const data = await res.json();
      document.getElementById("chatTitlePill").textContent = data.title || "Chat";
      (data.messages || []).forEach((m) => appendMessageBubble(m.role, m.content, m.timestamp || ""));
      updateProjectFilesBar(data.files || []);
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

    async function sendMessage() {
      const promptEl = document.getElementById("prompt");
      const text = promptEl.value.trim();
      if (!text) return;

      document.getElementById("startBtn").disabled = true;
      promptEl.value = "";
      autoGrow(promptEl);

      appendMessageBubble("user", text, "just now");
      const thinkingRow = appendThinkingBubble();
      startWordStreamer(thinkingRow);

      try {
        const res = await fetch("/api/jobs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: text, user_id: currentUser, chat_id: activeChatId, mode: "chat" })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Request failed");
        activeJobId = data.job_id;
        activeChatId = data.chat_id;
        document.getElementById("chatTitlePill").textContent = text.slice(0, 42);
        refreshChatList();

        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(pollJob, 200);
        pollJob();
      } catch (err) {
        if (wordTimer) clearInterval(wordTimer);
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
          clearInterval(pollTimer);
          if (wordTimer) clearInterval(wordTimer);
          document.getElementById("startBtn").disabled = false;
          if (currentStreamingBubble) {
            const thinking = currentStreamingBubble.querySelector(".thinking-row");
            if (thinking) thinking.style.display = "none";
            currentStreamingBubble.querySelector(".ai-content").textContent = "Connection reset — please send again.";
          }
          return;
        }
        const data = await res.json();
        if (data.stream_text) {
          targetStreamText = data.stream_text;
        }

        if (data.status === "completed" || data.status === "failed") {
          clearInterval(pollTimer);
          if (wordTimer) clearInterval(wordTimer);
          document.getElementById("startBtn").disabled = false;

          if (currentStreamingBubble) {
            const thinking = currentStreamingBubble.querySelector(".thinking-row");
            if (thinking) thinking.style.display = "none";
            const finalBody = data.status === "completed"
              ? (data.reply_text || data.stream_text || "Done.")
              : ("Sorry, error aaya: " + (data.error || "Unknown error"));
            renderFormattedReply(finalBody, currentStreamingBubble.querySelector(".ai-content"));
          }
          if (data.files && data.files.length > 0) {
            await updateProjectFilesBar(data.files);
          }
          refreshChatList();
        }
      } catch (err) {
        console.error(err);
      }
    }

    refreshChatList();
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
            _persist_job_locked(job)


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
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id].stream_text = text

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
            reply_text, _ = BROWSER_WORKER.run_chat_turn(
                user_id=user_id,
                chat_id=chat_id,
                user_message=req.prompt,
                storage=STORAGE,
                github_sync=GITHUB_SYNC,
                log_fn=log,
                on_project_dir=set_project_dir,
                on_stream_fn=on_stream,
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
        with JOBS_LOCK:
            JOBS[job_id].error = str(exc)
            JOBS[job_id].status = "failed"
            _persist_job_locked(JOBS[job_id])


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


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


@app.get("/api/chats")
def list_user_chats(user_id: str = Query("default")) -> dict:
    uid = sanitize_id(user_id, "default")
    if GITHUB_SYNC.enabled and not STORAGE.list_chats(uid):
        try:
            GITHUB_SYNC.restore_user_data(STORAGE, uid)
        except Exception:
            pass
    return {
        "user_id": uid,
        "github_sync": GITHUB_SYNC.enabled,
        "chats": STORAGE.list_chats(uid),
    }


@app.get("/api/chats/{chat_id}")
def get_user_chat(chat_id: str, user_id: str = Query("default")) -> dict:
    uid = sanitize_id(user_id, "default")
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


@app.post("/api/jobs")
def create_job(req: JobRequest) -> dict[str, str]:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")
    uid = sanitize_id(req.user_id, "default")
    cid = sanitize_id(req.chat_id or uuid.uuid4().hex[:10], "chat")
    if req.mode == "chat":
        STORAGE.get_or_create_chat(uid, cid, title=req.prompt.strip()[:52])

    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = JobState(job_id=job_id, user_id=uid, chat_id=cid)
        _persist_job_locked(JOBS[job_id])

    thread = threading.Thread(target=_run_job_thread, args=(job_id, req, uid, cid), daemon=True)
    thread.start()
    return {"job_id": job_id, "chat_id": cid}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = _get_job_or_load(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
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
        "error": job.error,
        "files": files,
    }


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
