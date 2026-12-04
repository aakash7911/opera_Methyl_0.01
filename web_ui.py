"""Simple FastAPI Web UI for modular Gemini code generation (no login/VNC screen)."""

from __future__ import annotations

import io
import json
import os
import signal
import threading
import traceback
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from api_client import DemoTestClient
from browser_worker import BrowserWorker
from code_utils import resolve_safe_path
from config import WorkflowConfig
from workflow import CodeGenerationWorkflow


app = FastAPI(title="Methyl — AI Code Studio", version="0.4.0")
BROWSER_WORKER = BrowserWorker()


class JobRequest(BaseModel):
    prompt: str
    project_name: str | None = None
    mode: str = "browser_fast"  # browser_fast | browser_persistent | demo | browser_cdp


@dataclass
class JobState:
    job_id: str
    status: str = "queued"  # queued | running | completed | failed
    logs: list[str] = field(default_factory=list)
    stream_text: str = ""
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
            "status": job.status,
            "logs": job.logs,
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
            status=raw.get("status", "failed"),
            logs=raw.get("logs", []),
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
  <title>Methyl — AI Code Studio</title>
  <style>
    :root {
      --bg: #080514;
      --bg-panel: rgba(19, 13, 38, 0.88);
      --bg-card: rgba(24, 17, 48, 0.92);
      --bg-input: #0e0920;
      --border: rgba(168, 85, 247, 0.28);
      --border-glow: rgba(168, 85, 247, 0.58);
      --text: #f1f5f9;
      --muted: #9ca3af;
      --cyan: #38bdf8;
      --purple: #a855f7;
      --pink: #ec4899;
      --grad: linear-gradient(90deg, #38bdf8 0%, #8b5cf6 50%, #ec4899 100%);
      --grad-soft: linear-gradient(135deg, rgba(56,189,248,0.16), rgba(168,85,247,0.16), rgba(236,72,153,0.16));
    }
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; }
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

    /* Top Header */
    .topbar {
      height: 60px;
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
    .brand-left { display: flex; align-items: center; gap: 12px; }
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
    }
    .brand-logo {
      font-size: 1.32rem;
      font-weight: 800;
      letter-spacing: 0.3px;
      background: var(--grad);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }
    .pill {
      padding: 6px 12px;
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
    .pill.running { border-color: #38bdf8; color: #7dd3fc; }
    .pill.completed { border-color: #22c55e; color: #86efac; }
    .pill.failed { border-color: #ef4444; color: #fca5a5; }
    .top-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

    /* Workspace Layout */
    .workspace {
      flex: 1;
      display: flex;
      gap: 12px;
      padding: 12px 14px 14px;
      min-height: 0;
    }

    /* Sidebar */
    .sidebar {
      width: 270px;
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
    .mode-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    .mode-chip {
      padding: 8px 6px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--bg-input);
      color: var(--muted);
      font-size: 0.76rem;
      font-weight: 600;
      cursor: pointer;
      text-align: center;
    }
    .mode-chip.active {
      background: linear-gradient(135deg, rgba(139, 92, 246, 0.35), rgba(236, 72, 153, 0.25));
      border-color: #a855f7;
      color: #fff;
      box-shadow: 0 0 12px rgba(168, 85, 247, 0.25);
    }
    .side-input {
      width: 100%;
      background: var(--bg-input);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 10px;
      padding: 9px 10px;
      font-size: 0.84rem;
      outline: none;
    }
    .side-input:focus { border-color: #a855f7; }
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
      background: rgba(139, 92, 246, 0.14);
    }

    /* Main Chat Area */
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
    .hero {
      max-width: 760px;
      margin: auto;
      text-align: center;
      padding: 20px 10px;
    }
    .hero-title {
      font-size: 2.2rem;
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
      .sidebar { position: fixed; left: 14px; top: 78px; bottom: 14px; z-index: 40; }
    }
    .starter-card {
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 13px 14px;
      cursor: pointer;
      transition: border-color 0.15s, transform 0.15s;
    }
    .starter-card:hover {
      border-color: #a855f7;
      transform: translateY(-2px);
      background: var(--grad-soft);
    }
    .starter-card strong { display: block; font-size: 0.9rem; margin-bottom: 3px; color: #e9d5ff; }
    .starter-card span { font-size: 0.8rem; color: var(--muted); }

    /* Chat Messages */
    .msg-row {
      max-width: 880px;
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
      padding: 12px 16px;
      max-width: 78%;
      white-space: pre-wrap;
      font-size: 0.94rem;
    }
    .bubble-ai {
      flex: 1;
      min-width: 0;
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 14px 16px;
    }
    .steps-toggle {
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.82rem;
      color: #c4b5fd;
      cursor: pointer;
      padding-bottom: 8px;
      border-bottom: 1px solid rgba(168, 85, 247, 0.16);
      margin-bottom: 10px;
    }
    .logs-pre {
      margin: 0 0 12px;
      background: #080514;
      border: 1px solid rgba(139, 92, 246, 0.22);
      border-radius: 10px;
      padding: 10px 12px;
      font-size: 0.78rem;
      color: #cbd5e1;
      max-height: 170px;
      overflow: auto;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .file-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
    .file-tab {
      background: var(--bg-input);
      border: 1px solid var(--border);
      color: var(--muted);
      padding: 6px 11px;
      border-radius: 8px;
      font-size: 0.8rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      cursor: pointer;
    }
    .file-tab.active {
      border-color: #38bdf8;
      color: #fff;
      background: rgba(56, 189, 248, 0.14);
    }
    .code-box-wrap {
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      background: #060311;
    }
    .code-toolbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 8px 12px;
      background: rgba(30, 20, 60, 0.85);
      border-bottom: 1px solid var(--border);
      font-size: 0.8rem;
    }
    .code-pre {
      margin: 0;
      padding: 14px;
      max-height: 400px;
      overflow: auto;
      font-size: 0.84rem;
      line-height: 1.5;
      color: #e2e8f0;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      white-space: pre;
    }

    /* Bottom Composer */
    .composer-wrap {
      padding: 10px 18px 16px;
      border-top: 1px solid rgba(168, 85, 247, 0.16);
    }
    .composer {
      max-width: 880px;
      margin: 0 auto;
      background: var(--bg-input);
      border: 1px solid var(--border-glow);
      border-radius: 16px;
      padding: 10px 12px;
      box-shadow: 0 0 22px rgba(139, 92, 246, 0.18);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .composer textarea {
      width: 100%;
      background: transparent;
      border: none;
      color: var(--text);
      font-size: 0.96rem;
      font-family: inherit;
      resize: none;
      min-height: 46px;
      max-height: 180px;
      outline: none;
      line-height: 1.45;
    }
    .composer-foot {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    .send-btn {
      background: var(--grad);
      color: #fff;
      border: none;
      border-radius: 10px;
      padding: 9px 18px;
      font-weight: 700;
      font-size: 0.9rem;
      cursor: pointer;
      box-shadow: 0 0 18px rgba(236, 72, 153, 0.35);
    }
    .send-btn:disabled { opacity: 0.5; cursor: not-allowed; }

    /* Live Preview Modal */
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
      <span class="pill" style="cursor:default; color:#c4b5fd;">AI Code Studio</span>
    </div>
    <div class="top-actions">
      <span id="statusBadge" class="pill">idle</span>
      <a class="pill" href="/debug/screenshot" target="_blank">Screenshot</a>
      <button id="restartBtn" class="pill" onclick="restartServer()">Restart Server</button>
      <a id="downloadLink" class="pill grad" href="#" style="display:none;">Download ZIP</a>
    </div>
  </header>

  <div class="workspace">
    <aside id="sidebar" class="sidebar">
      <button class="new-chat-btn" onclick="newChat()">+ New Chat</button>

      <div>
        <div class="sec-label">Generation Mode</div>
        <div class="mode-grid">
          <button class="mode-chip active" data-mode="browser_fast" onclick="selectMode(this)">Fast 1-Shot</button>
          <button class="mode-chip" data-mode="browser_persistent" onclick="selectMode(this)">Multi-File</button>
          <button class="mode-chip" data-mode="demo" onclick="selectMode(this)">Demo Test</button>
          <button class="mode-chip" data-mode="browser_cdp" onclick="selectMode(this)">Local CDP</button>
        </div>
      </div>

      <div>
        <div class="sec-label">Project Folder (Optional)</div>
        <input id="projectName" class="side-input" type="text" placeholder="my_methyl_app" />
      </div>

      <div style="display:flex; flex-direction:column; min-height:0; flex:1;">
        <div class="sec-label">Recent Chats</div>
        <div id="historyList" class="history-list"></div>
      </div>
    </aside>

    <main class="chat-main">
      <div id="chatScroll" class="chat-scroll">
        <div id="welcomeHero" class="hero">
          <h1 class="hero-title">Hello, I'm Methyl</h1>
          <div class="hero-sub">
            Colorful, clean, aur exact runnable code banwayein — ChatGPT &amp; Gemini style workspace, bina kisi API key ke.
          </div>
          <div class="starter-grid">
            <div class="starter-card" onclick="useStarter('Ek colorful neon dark login & signup page bnao HTML CSS JS me smooth animations ke saath')">
              <strong>Colorful Login UI</strong>
              <span>Neon dark HTML/CSS/JS login + signup animations</span>
            </div>
            <div class="starter-card" onclick="useStarter('Bermuda Triangle ke rahasya par ek After-Effects style zoom-in zoom-out animated Hindi story video canvas HTML me bnao')">
              <strong>After-Effects Video Canvas</strong>
              <span>Zoom-in/out kinetic Hindi story scene in HTML</span>
            </div>
            <div class="starter-card" onclick="useStarter('Ek complete Python FastAPI Todo REST API bnao SQLite aur clean endpoints ke saath')">
              <strong>FastAPI Backend</strong>
              <span>Python REST API with SQLite &amp; clean routes</span>
            </div>
            <div class="starter-card" onclick="useStarter('Ek modern crypto/analytics dashboard HTML me bnao charts aur dark glassmorphism UI ke saath')">
              <strong>Analytics Dashboard</strong>
              <span>Interactive colorful dark dashboard in HTML</span>
            </div>
          </div>
        </div>
      </div>

      <div class="composer-wrap">
        <div class="composer">
          <textarea
            id="prompt"
            placeholder="Ask Methyl to build anything... (Enter to send, Shift+Enter for new line)"
            onkeydown="handleComposerKey(event)"
          ></textarea>
          <div class="composer-foot">
            <span id="modeLabel" style="font-size:0.78rem; color:#a78bfa;">Mode: Fast 1-Shot (Lowest RAM)</span>
            <button id="startBtn" class="send-btn" onclick="startJob()">Generate ✨</button>
          </div>
        </div>
      </div>
    </main>
  </div>

  <div id="previewModal" class="modal-bg" onclick="if(event.target===this) closeHtmlModal()">
    <div class="modal-card">
      <div class="modal-head">
        <strong id="modalTitle">Live HTML Preview</strong>
        <button class="pill" onclick="closeHtmlModal()">Close ✕</button>
      </div>
      <iframe id="modalFrame" class="modal-frame" sandbox="allow-scripts"></iframe>
    </div>
  </div>

  <script>
    let currentMode = "browser_fast";
    let activeJobId = null;
    let pollTimer = null;
    let activeFiles = [];
    let selectedFile = null;
    let fileCache = {};
    let logsExpanded = true;

    const MODE_NAMES = {
      browser_fast: "Fast 1-Shot (Lowest RAM)",
      browser_persistent: "Multi-File Architect",
      demo: "Demo / Dry-Run Test",
      browser_cdp: "Local Opera / Chrome CDP"
    };

    function toggleSidebar() {
      document.getElementById("sidebar").classList.toggle("collapsed");
    }

    function selectMode(btn) {
      document.querySelectorAll(".mode-chip").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      currentMode = btn.dataset.mode;
      document.getElementById("modeLabel").textContent = "Mode: " + (MODE_NAMES[currentMode] || currentMode);
    }

    function useStarter(text) {
      const ta = document.getElementById("prompt");
      ta.value = text;
      ta.focus();
    }

    function handleComposerKey(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        startJob();
      }
    }

    function setBadge(status) {
      const b = document.getElementById("statusBadge");
      b.textContent = status;
      b.className = "pill " + status;
    }

    function escapeHtml(str) {
      return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    function saveHistory(jobId, promptText) {
      const items = JSON.parse(localStorage.getItem("methyl_history") || "[]").filter((x) => x.jobId !== jobId);
      items.unshift({ jobId, title: promptText.slice(0, 48), prompt: promptText });
      localStorage.setItem("methyl_history", JSON.stringify(items.slice(0, 20)));
      renderHistory();
    }

    function renderHistory() {
      const list = document.getElementById("historyList");
      const items = JSON.parse(localStorage.getItem("methyl_history") || "[]");
      list.innerHTML = "";
      items.forEach((item) => {
        const btn = document.createElement("button");
        btn.className = "hist-item" + (item.jobId === activeJobId ? " active" : "");
        btn.textContent = item.title;
        btn.title = item.prompt;
        btn.onclick = () => loadChat(item.jobId, item.prompt);
        list.appendChild(btn);
      });
    }

    function newChat() {
      if (pollTimer) clearInterval(pollTimer);
      activeJobId = null;
      activeFiles = [];
      selectedFile = null;
      fileCache = {};
      setBadge("idle");
      document.getElementById("downloadLink").style.display = "none";
      document.getElementById("startBtn").disabled = false;
      const scroll = document.getElementById("chatScroll");
      scroll.querySelectorAll(".msg-row").forEach((n) => n.remove());
      document.getElementById("welcomeHero").style.display = "block";
      renderHistory();
    }

    function renderConversationShell(promptText) {
      document.getElementById("welcomeHero").style.display = "none";
      const scroll = document.getElementById("chatScroll");
      scroll.querySelectorAll(".msg-row").forEach((n) => n.remove());

      const userRow = document.createElement("div");
      userRow.className = "msg-row user";
      userRow.innerHTML = `<div class="bubble-user">${escapeHtml(promptText)}</div>`;

      const aiRow = document.createElement("div");
      aiRow.className = "msg-row";
      aiRow.innerHTML = `
        <div class="avatar">M</div>
        <div class="bubble-ai">
          <div class="steps-toggle" onclick="toggleLogs()">
            <span id="stepSummary">⚡ Methyl is working...</span>
            <span id="toggleArrow">▾</span>
          </div>
          <pre id="logsBox" class="logs-pre">Starting job...</pre>
          <div id="filesSection" style="display:none;">
            <div id="fileTabs" class="file-tabs"></div>
            <div class="code-box-wrap">
              <div class="code-toolbar">
                <strong id="codeFileName">file</strong>
                <div style="display:flex; gap:8px;">
                  <button id="liveRunBtn" class="pill" style="padding:4px 10px; display:none;" onclick="openHtmlModal()">▶ Live Preview</button>
                  <button id="copyBtn" class="pill" style="padding:4px 10px;" onclick="copyActiveCode()">Copy Code</button>
                </div>
              </div>
              <pre id="filePreview" class="code-pre"></pre>
            </div>
          </div>
        </div>`;

      scroll.appendChild(userRow);
      scroll.appendChild(aiRow);
      scroll.scrollTop = scroll.scrollHeight;
    }

    function toggleLogs() {
      logsExpanded = !logsExpanded;
      const el = document.getElementById("logsBox");
      const arrow = document.getElementById("toggleArrow");
      if (el) el.style.display = logsExpanded ? "block" : "none";
      if (arrow) arrow.textContent = logsExpanded ? "▾" : "▸";
    }

    async function loadChat(jobId, promptText) {
      if (pollTimer) clearInterval(pollTimer);
      activeJobId = jobId;
      activeFiles = [];
      selectedFile = null;
      fileCache = {};
      renderConversationShell(promptText);
      renderHistory();
      await pollJob();
      if (document.getElementById("statusBadge").textContent === "running") {
        pollTimer = setInterval(pollJob, 1200);
      }
    }

    async function startJob() {
      const promptEl = document.getElementById("prompt");
      const prompt = promptEl.value.trim();
      if (!prompt) {
        promptEl.focus();
        return;
      }
      const projectName = document.getElementById("projectName").value.trim() || null;

      document.getElementById("startBtn").disabled = true;
      document.getElementById("downloadLink").style.display = "none";
      activeFiles = [];
      selectedFile = null;
      fileCache = {};
      logsExpanded = true;
      setBadge("running");
      renderConversationShell(prompt);

      try {
        const res = await fetch("/api/jobs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt, project_name: projectName, mode: currentMode })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Request failed");
        activeJobId = data.job_id;
        saveHistory(activeJobId, prompt);
        promptEl.value = "";
        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(pollJob, 800);
        pollJob();
      } catch (err) {
        setBadge("failed");
        document.getElementById("logsBox").textContent = "Error: " + err.message;
        document.getElementById("startBtn").disabled = false;
      }
    }

    async function pollJob() {
      if (!activeJobId) return;
      try {
        const res = await fetch(`/api/jobs/${activeJobId}`);
        if (res.status === 404) {
          clearInterval(pollTimer);
          setBadge("failed");
          document.getElementById("startBtn").disabled = false;
          const logsEl = document.getElementById("logsBox");
          if (logsEl) {
            logsEl.textContent += "\\n[ERROR] Server restarted mid-job (Render 512MB RAM limit). Please retry.";
            logsEl.scrollTop = logsEl.scrollHeight;
          }
          return;
        }
        const data = await res.json();
        setBadge(data.status);

        const logs = data.logs || [];
        const logsEl = document.getElementById("logsBox");
        if (logsEl) {
          logsEl.textContent = logs.join("\\n") || "Waiting...";
          logsEl.scrollTop = logsEl.scrollHeight;
        }
        const sumEl = document.getElementById("stepSummary");
        if (sumEl && logs.length > 0) {
          sumEl.textContent = logs[logs.length - 1].slice(0, 95);
        }

        const files = data.files || [];
        if (files.length > 0) {
          document.getElementById("filesSection").style.display = "block";
          const dl = document.getElementById("downloadLink");
          dl.href = `/api/jobs/${activeJobId}/download`;
          dl.style.display = "inline-flex";

          if (JSON.stringify(files) !== JSON.stringify(activeFiles)) {
            activeFiles = files;
            renderFileTabs(files);
            if (!selectedFile || !files.includes(selectedFile)) {
              await previewFile(files[0]);
            }
          }
        } else if (data.stream_text) {
          document.getElementById("filesSection").style.display = "block";
          document.getElementById("codeFileName").textContent = "⚡ Live Streaming from Methyl...";
          const preEl = document.getElementById("filePreview");
          preEl.textContent = data.stream_text;
          preEl.scrollTop = preEl.scrollHeight;
        }

        if (data.status === "completed" || data.status === "failed") {
          clearInterval(pollTimer);
          document.getElementById("startBtn").disabled = false;
          if (data.status === "completed" && sumEl) {
            sumEl.textContent = `✅ Generated ${files.length} file(s) ready!`;
          }
        }
      } catch (err) {
        console.error(err);
      }
    }

    function renderFileTabs(files) {
      const tabs = document.getElementById("fileTabs");
      tabs.innerHTML = "";
      files.forEach((fp) => {
        const btn = document.createElement("button");
        btn.className = "file-tab" + (fp === selectedFile ? " active" : "");
        btn.textContent = fp;
        btn.onclick = () => previewFile(fp);
        tabs.appendChild(btn);
      });
    }

    async function previewFile(filePath) {
      if (!activeJobId) return;
      selectedFile = filePath;
      renderFileTabs(activeFiles);
      const res = await fetch(`/api/jobs/${activeJobId}/file?path=${encodeURIComponent(filePath)}`);
      const data = await res.json();
      const content = data.content || "";
      fileCache[filePath] = content;
      document.getElementById("codeFileName").textContent = filePath;
      document.getElementById("filePreview").textContent = content;
      const runBtn = document.getElementById("liveRunBtn");
      runBtn.style.display = filePath.toLowerCase().endsWith(".html") ? "inline-flex" : "none";
    }

    async function copyActiveCode() {
      if (!selectedFile) return;
      const text = fileCache[selectedFile] || "";
      await navigator.clipboard.writeText(text);
      const btn = document.getElementById("copyBtn");
      btn.textContent = "Copied!";
      setTimeout(() => { btn.textContent = "Copy Code"; }, 1400);
    }

    function openHtmlModal() {
      if (!selectedFile) return;
      document.getElementById("modalTitle").textContent = "Live Preview — " + selectedFile;
      document.getElementById("modalFrame").srcdoc = fileCache[selectedFile] || "";
      document.getElementById("previewModal").style.display = "flex";
    }

    function closeHtmlModal() {
      document.getElementById("previewModal").style.display = "none";
      document.getElementById("modalFrame").srcdoc = "";
    }

    async function restartServer() {
      const btn = document.getElementById("restartBtn");
      btn.disabled = true;
      btn.textContent = "Restarting...";
      setBadge("running");
      try {
        await fetch("/api/server/restart", { method: "POST" });
      } catch (e) {}

      for (let i = 0; i < 20; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        try {
          const h = await fetch("/health");
          if (h.ok) {
            setBadge("idle");
            btn.disabled = false;
            btn.textContent = "Restart Server";
            document.getElementById("startBtn").disabled = false;
            return;
          }
        } catch (e) {}
      }
      btn.disabled = false;
      btn.textContent = "Restart Server";
    }

    renderHistory();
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


def _run_job_thread(job_id: str, req: JobRequest) -> None:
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

    log(f"[JOB] Starting mode={req.mode}, project_name={req.project_name or '(auto)'}")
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
        elif req.mode in ("browser_fast", "browser_persistent", "browser_cdp"):
            project_dir = BROWSER_WORKER.run_project(
                prompt=req.prompt,
                project_name=req.project_name,
                log_fn=log,
                mode=req.mode,
                on_project_dir=set_project_dir,
                on_stream_fn=on_stream,
            )
        else:
            raise ValueError(f"Unsupported mode: {req.mode}")

        with JOBS_LOCK:
            JOBS[job_id].project_dir = project_dir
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
    """Close browser and ask supervisor loop (docker/run.sh) to restart uvicorn cleanly."""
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


@app.post("/api/jobs")
def create_job(req: JobRequest) -> dict[str, str]:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")
    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = JobState(job_id=job_id)
        _persist_job_locked(JOBS[job_id])

    thread = threading.Thread(target=_run_job_thread, args=(job_id, req), daemon=True)
    thread.start()
    return {"job_id": job_id}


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
        "status": job.status,
        "logs": list(job.logs),
        "stream_text": job.stream_text,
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
