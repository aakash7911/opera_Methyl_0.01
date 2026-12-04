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


app = FastAPI(title="Opera Methyl — Code Generator UI", version="0.3.0")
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
  <title>Opera Methyl — Code Generator</title>
  <style>
    :root {
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0ea5e9;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .wrap { max-width: 1080px; margin: 0 auto; padding: 24px 16px 48px; }
    h1 { margin: 0 0 6px; font-size: 1.45rem; }
    .sub { color: var(--muted); margin-bottom: 18px; font-size: 0.9rem; }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      margin-bottom: 16px;
    }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    @media (max-width: 820px) { .grid { grid-template-columns: 1fr; } }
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
    textarea { min-height: 140px; resize: vertical; }
    button, .btn-link {
      background: var(--accent);
      color: #082f49;
      font-weight: 600;
      border: none;
      border-radius: 8px;
      padding: 10px 16px;
      cursor: pointer;
      text-decoration: none;
      font-size: 0.9rem;
      display: inline-block;
    }
    button:hover, .btn-link:hover { background: var(--accent-hover); }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    .badge {
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      background: #334155;
    }
    .badge.completed { background: #14532d; color: #86efac; }
    .badge.failed { background: #7f1d1d; color: #fecaca; }
    .badge.running { background: #0c4a6e; color: #7dd3fc; }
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
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Opera Methyl — Code Generator</h1>
    <div class="sub">
      Seedha prompt likhein aur modular code generate karein (bina API key aur bina login screen ke).
    </div>

    <div class="grid">
      <div class="card">
        <label for="mode">Mode</label>
        <select id="mode">
          <option value="browser_fast">Fast Browser Mode (1-Shot, Lowest RAM — Recommended)</option>
          <option value="browser_persistent">Multi-File Architect Mode (Gemini Web)</option>
          <option value="demo">Demo / Dry-Run Mode (Instant Test)</option>
          <option value="browser_cdp">Local Opera / Chrome CDP (Port 9222)</option>
        </select>

        <label for="projectName">Project Name (optional)</label>
        <input id="projectName" type="text" placeholder="my_awesome_app" />

        <label for="prompt">Kya banana hai? (Project Prompt)</label>
        <textarea id="prompt" placeholder="Example: Ek Python FastAPI todo app bnao SQLite ke saath..."></textarea>

        <div class="toolbar" style="margin-top:14px;">
          <button id="startBtn" onclick="startJob()">Generate Project</button>
          <button id="restartBtn" onclick="restartServer()" style="background:#334155; color:#e2e8f0;">Restart Server</button>
          <span id="statusBadge" class="badge">idle</span>
        </div>
      </div>

      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
          <strong>Live Workflow Logs</strong>
          <div>
            <a class="btn-link" href="/debug/screenshot" target="_blank" style="background:#334155; color:#e2e8f0; margin-right:6px;">Screenshot</a>
            <a id="downloadLink" class="btn-link" href="#" style="display:none;">Download ZIP</a>
          </div>
        </div>
        <pre id="logsBox">Ready. Prompt likh kar "Generate Project" dabayein.</pre>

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
      try {
        const res = await fetch(`/api/jobs/${activeJobId}`);
        if (res.status === 404) {
          clearInterval(pollTimer);
          setBadge("failed");
          document.getElementById("startBtn").disabled = false;
          const logsEl = document.getElementById("logsBox");
          logsEl.textContent += "\\n[ERROR] Server restarted mid-job (Render Free 512MB RAM limit ya new deploy). Please retry or use Demo Mode / local Mac.";
          logsEl.scrollTop = logsEl.scrollHeight;
          return;
        }
        const data = await res.json();
        setBadge(data.status);
        const logsEl = document.getElementById("logsBox");
        logsEl.textContent = (data.logs || []).join("\\n") || "Waiting...";
        logsEl.scrollTop = logsEl.scrollHeight;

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

        if ((data.files || []).length > 0) {
          const dl = document.getElementById("downloadLink");
          dl.href = `/api/jobs/${activeJobId}/download`;
          dl.style.display = "inline-block";
        }

        if (data.status === "completed" || data.status === "failed") {
          clearInterval(pollTimer);
          document.getElementById("startBtn").disabled = false;
        }
      } catch (err) {
        console.error(err);
      }
    }

    async function restartServer() {
      const btn = document.getElementById("restartBtn");
      btn.disabled = true;
      btn.textContent = "Restarting...";
      setBadge("running");
      const logsEl = document.getElementById("logsBox");
      logsEl.textContent = "Restarting server (auto-supervisor)...";
      try {
        await fetch("/api/server/restart", { method: "POST" });
      } catch (e) {}

      for (let i = 0; i < 20; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        try {
          const h = await fetch("/health");
          if (h.ok) {
            setBadge("idle");
            logsEl.textContent = "Server restarted and ready!";
            btn.disabled = false;
            btn.textContent = "Restart Server";
            document.getElementById("startBtn").disabled = false;
            return;
          }
        } catch (e) {}
      }
      logsEl.textContent = "Server restart taking longer than expected — refresh page.";
      btn.disabled = false;
      btn.textContent = "Restart Server";
    }

    async function previewFile(filePath) {
      if (!activeJobId) return;
      const res = await fetch(`/api/jobs/${activeJobId}/file?path=${encodeURIComponent(filePath)}`);
      const data = await res.json();
      document.getElementById("previewTitle").textContent = "Preview: " + filePath;
      document.getElementById("filePreview").textContent = data.content || "";
    }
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
