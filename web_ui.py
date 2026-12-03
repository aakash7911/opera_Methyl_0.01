"""FastAPI Web UI with integrated noVNC browser login + modular Gemini code generation."""

from __future__ import annotations

import io
import threading
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from api_client import DemoTestClient
from browser_worker import BrowserWorker
from code_utils import resolve_safe_path
from config import WorkflowConfig
from workflow import CodeGenerationWorkflow


app = FastAPI(title="Opera Methyl — Gemini Browser Code Generator", version="0.2.0")
BROWSER_WORKER = BrowserWorker()


class JobRequest(BaseModel):
    prompt: str
    project_name: str | None = None
    mode: str = "browser_persistent"  # browser_persistent | browser_cdp | demo


class BrowserOpenRequest(BaseModel):
    mode: str = "browser_persistent"


@dataclass
class JobState:
    job_id: str
    status: str = "queued"  # queued | running | completed | failed
    logs: list[str] = field(default_factory=list)
    project_dir: Path | None = None
    error: str | None = None


JOBS: dict[str, JobState] = {}
JOBS_LOCK = threading.Lock()


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Opera Methyl — Gemini Browser Code Generator</title>
  <style>
    :root {
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0ea5e9;
      --ok: #22c55e;
      --warn: #f59e0b;
      --err: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 20px 16px 48px; }
    h1 { margin: 0 0 4px; font-size: 1.45rem; }
    .sub { color: var(--muted); margin-bottom: 16px; font-size: 0.9rem; }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      margin-bottom: 16px;
    }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    @media (max-width: 840px) { .grid { grid-template-columns: 1fr; } }
    .toolbar { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
    label { display: block; font-size: 0.85rem; color: var(--muted); margin: 10px 0 4px; }
    input, select, textarea {
      width: 100%;
      background: #0b1220;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      font-size: 0.92rem;
      font-family: inherit;
    }
    textarea { min-height: 135px; resize: vertical; }
    button, .btn-link {
      background: var(--accent);
      color: #082f49;
      font-weight: 600;
      border: none;
      border-radius: 8px;
      padding: 9px 15px;
      cursor: pointer;
      text-decoration: none;
      font-size: 0.88rem;
      display: inline-block;
    }
    button:hover, .btn-link:hover { background: var(--accent-hover); }
    button.secondary, .btn-link.secondary {
      background: #334155;
      color: var(--text);
    }
    button.secondary:hover, .btn-link.secondary:hover { background: #475569; }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    .badge {
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      background: #334155;
    }
    .badge.completed, .badge.ready { background: #14532d; color: #86efac; }
    .badge.failed { background: #7f1d1d; color: #fecaca; }
    .badge.running, .badge.waiting { background: #0c4a6e; color: #7dd3fc; }
    pre {
      background: #0b1220;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      overflow: auto;
      font-size: 0.82rem;
      max-height: 290px;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .file-list { list-style: none; padding: 0; margin: 8px 0 0; max-height: 180px; overflow-y: auto; }
    .file-list li button {
      width: 100%;
      text-align: left;
      background: #0b1220;
      color: var(--text);
      border: 1px solid var(--border);
      margin-bottom: 6px;
      padding: 7px 10px;
      font-weight: 500;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.82rem;
    }
    .file-list li button:hover { border-color: var(--accent); }
    .vnc-frame {
      width: 100%;
      height: 560px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: #000;
      margin-top: 12px;
      display: none;
    }
    .hint { font-size: 0.82rem; color: var(--muted); margin-top: 8px; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Opera Methyl — No-API Browser Gemini Code Generator</h1>
    <div class="sub">
      Browser khol kar apni Google Email &amp; Gemini Pro se login karein — bina kisi API key ke modular code generate karein.
    </div>

    <div class="card">
      <div class="toolbar">
        <button id="openBrowserBtn" onclick="openBrowser()">1. Open Browser</button>
        <button class="secondary" onclick="toggleVncEmbed()">2. Show / Hide Browser Screen (Login Here)</button>
        <a class="btn-link secondary" href="/vnc/vnc.html?autoconnect=true&resize=scale&path=vnc/websockify" target="_blank">Open Screen in Full Tab ↗</a>
        <button class="secondary" onclick="checkBrowserStatus()">3. Check Login Status</button>
        <span id="browserBadge" class="badge">browser: closed</span>
      </div>
      <div class="hint" id="browserHint">
        Step 1 dabayein -> Step 2 me dikh rahe browser me apni email se Gemini login &amp; Pro model select karein -> phir neeche prompt chalayein.
      </div>
      <iframe id="vncFrame" class="vnc-frame" src=""></iframe>
    </div>

    <div class="grid">
      <div class="card">
        <label for="mode">Execution Mode</label>
        <select id="mode">
          <option value="browser_persistent">Logged-in Browser (Docker / Local Chromium — No API)</option>
          <option value="demo">Demo / Dry-Run Mode (Offline UI Test)</option>
          <option value="browser_cdp">Local Opera / Chrome CDP (Port 9222)</option>
        </select>

        <label for="projectName">Project Name (optional)</label>
        <input id="projectName" type="text" placeholder="my_awesome_app" />

        <label for="prompt">Kya banana hai? (Project Prompt)</label>
        <textarea id="prompt" placeholder="Example: Ek Python FastAPI todo app bnao JWT auth aur SQLite ke saath..."></textarea>

        <div class="toolbar" style="margin-top:14px;">
          <button id="startBtn" onclick="startJob()">Generate Project</button>
          <span id="statusBadge" class="badge">idle</span>
        </div>
      </div>

      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong>Live Workflow Logs</strong>
          <a id="downloadLink" class="btn-link" href="#" style="display:none;">Download ZIP</a>
        </div>
        <pre id="logsBox">Ready. Pehle browser login karein ya Demo mode test karein.</pre>

        <strong>Generated Files</strong>
        <ul id="filesList" class="file-list"></ul>
      </div>
    </div>

    <div class="card">
      <strong id="previewTitle">File Preview</strong>
      <pre id="filePreview">Kisi generated file par click karke code dekhein.</pre>
    </div>
  </div>

  <script>
    let activeJobId = null;
    let pollTimer = null;
    let vncVisible = false;

    async function openBrowser() {
      const btn = document.getElementById("openBrowserBtn");
      btn.disabled = true;
      btn.textContent = "Opening Browser...";
      try {
        const mode = document.getElementById("mode").value;
        const res = await fetch("/api/browser/open", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: mode === "browser_cdp" ? "browser_cdp" : "browser_persistent" })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to open browser");
        updateBrowserBadge(data);
        if (!vncVisible) toggleVncEmbed(true);
      } catch (err) {
        alert("Browser open error: " + err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "1. Open Browser";
      }
    }

    function toggleVncEmbed(forceShow = null) {
      const frame = document.getElementById("vncFrame");
      vncVisible = (forceShow !== null) ? forceShow : !vncVisible;
      if (vncVisible) {
        if (!frame.getAttribute("src")) {
          frame.setAttribute("src", "/vnc/vnc.html?autoconnect=true&resize=scale&path=vnc/websockify");
        }
        frame.style.display = "block";
      } else {
        frame.style.display = "none";
      }
    }

    async function checkBrowserStatus() {
      try {
        const res = await fetch("/api/browser/status");
        const data = await res.json();
        updateBrowserBadge(data);
      } catch (err) {
        console.error(err);
      }
    }

    function updateBrowserBadge(data) {
      const b = document.getElementById("browserBadge");
      const hint = document.getElementById("browserHint");
      if (!data.open) {
        b.textContent = "browser: closed";
        b.className = "badge";
        return;
      }
      if (data.logged_in) {
        b.textContent = "browser: Gemini Ready";
        b.className = "badge ready";
        hint.textContent = "Gemini logged in & ready! Ab neeche prompt daal kar Generate Project dabayein.";
      } else {
        b.textContent = "browser: waiting for login";
        b.className = "badge waiting";
        hint.textContent = "Browser screen khuli hai (" + (data.url || "gemini.google.com") + "). Apne email se login karein aur phir 'Check Login Status' dabayein.";
      }
    }

    async function startJob() {
      const prompt = document.getElementById("prompt").value.trim();
      if (!prompt) {
        alert("Please enter a prompt first.");
        return;
      }
      const mode = document.getElementById("mode").value;
      const projectName = document.getElementById("projectName").value.trim() || null;

      document.getElementById("startBtn").disabled = true;
      document.getElementById("downloadLink").style.display = "none";
      document.getElementById("filesList").innerHTML = "";
      document.getElementById("filePreview").textContent = "Generating...";
      document.getElementById("logsBox").textContent = "Starting job...";
      setBadge("running");

      try {
        const res = await fetch("/api/jobs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt, project_name: projectName, mode })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Request failed");
        activeJobId = data.job_id;
        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(pollJob, 1200);
        pollJob();
      } catch (err) {
        setBadge("failed");
        document.getElementById("logsBox").textContent = "Error: " + err.message;
        document.getElementById("startBtn").disabled = false;
      }
    }

    function setBadge(status) {
      const b = document.getElementById("statusBadge");
      b.textContent = status;
      b.className = "badge " + status;
    }

    async function pollJob() {
      if (!activeJobId) return;
      const res = await fetch(`/api/jobs/${activeJobId}`);
      const data = await res.json();
      setBadge(data.status);
      document.getElementById("logsBox").textContent = (data.logs || []).join("\\n") || "Waiting...";

      const ul = document.getElementById("filesList");
      ul.innerHTML = "";
      (data.files || []).forEach((filePath) => {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.textContent = filePath;
        btn.onclick = () => previewFile(filePath);
        li.appendChild(btn);
        ul.appendChild(li);
      });

      if (data.status === "completed" || data.status === "failed") {
        clearInterval(pollTimer);
        document.getElementById("startBtn").disabled = false;
        if (data.status === "completed") {
          const dl = document.getElementById("downloadLink");
          dl.href = `/api/jobs/${activeJobId}/download`;
          dl.style.display = "inline-block";
        }
      }
    }

    async function previewFile(filePath) {
      if (!activeJobId) return;
      const res = await fetch(`/api/jobs/${activeJobId}/file?path=${encodeURIComponent(filePath)}`);
      const data = await res.json();
      document.getElementById("previewTitle").textContent = "Preview: " + filePath;
      document.getElementById("filePreview").textContent = data.content || "";
    }

    checkBrowserStatus();
  </script>
</body>
</html>
"""


def _append_log(job_id: str, message: str) -> None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.logs.append(message)


def _run_job_thread(job_id: str, req: JobRequest) -> None:
    with JOBS_LOCK:
        JOBS[job_id].status = "running"

    def log(msg: str) -> None:
        _append_log(job_id, msg)

    try:
        if req.mode == "demo":
            client = DemoTestClient()
            workflow = CodeGenerationWorkflow(client=client, config=WorkflowConfig(), log_fn=log)  # type: ignore[arg-type]
            project_dir = workflow.run_new_project(req.prompt, project_name_override=req.project_name)
        elif req.mode in ("browser_persistent", "browser_cdp"):
            project_dir = BROWSER_WORKER.run_project(
                prompt=req.prompt,
                project_name=req.project_name,
                log_fn=log,
                mode=req.mode,
            )
        else:
            raise ValueError(f"Unsupported mode: {req.mode}")

        with JOBS_LOCK:
            JOBS[job_id].project_dir = project_dir
            JOBS[job_id].status = "completed"
    except Exception as exc:
        log(f"[ERROR] {exc}")
        with JOBS_LOCK:
            JOBS[job_id].error = str(exc)
            JOBS[job_id].status = "failed"


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/browser/open")
def open_browser(req: BrowserOpenRequest) -> dict:
    try:
        return BROWSER_WORKER.open_browser(mode=req.mode)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/browser/status")
def browser_status() -> dict:
    return BROWSER_WORKER.status()


@app.post("/api/jobs")
def create_job(req: JobRequest) -> dict[str, str]:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")
    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = JobState(job_id=job_id)

    thread = threading.Thread(target=_run_job_thread, args=(job_id, req), daemon=True)
    thread.start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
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
            "error": job.error,
            "files": files,
        }


@app.get("/api/jobs/{job_id}/file")
def read_generated_file(job_id: str, path: str = Query(...)) -> dict[str, str]:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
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
    with JOBS_LOCK:
        job = JOBS.get(job_id)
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
