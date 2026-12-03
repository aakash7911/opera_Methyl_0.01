"""Basic FastAPI Web UI for testing the Gemini Code Generator locally or on Render."""

from __future__ import annotations

import io
import os
import threading
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from api_client import DemoTestClient, GeminiAPIClient
from browser_client import GeminiBrowserClient
from code_utils import resolve_safe_path
from config import WorkflowConfig
from workflow import CodeGenerationWorkflow


app = FastAPI(title="Opera Methyl Code Generator UI", version="0.1.0")


class JobRequest(BaseModel):
    prompt: str
    project_name: str | None = None
    mode: str = "demo"  # demo | api | browser_persistent | browser_cdp
    api_key: str | None = None
    model: str = "gemini-2.5-pro"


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
  <title>Opera Methyl — Code Generator Test UI</title>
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
    .wrap { max-width: 1080px; margin: 0 auto; padding: 24px 16px 48px; }
    h1 { margin: 0 0 6px; font-size: 1.5rem; }
    .sub { color: var(--muted); margin-bottom: 20px; font-size: 0.92rem; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    @media (max-width: 820px) { .grid { grid-template-columns: 1fr; } }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
    }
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
    textarea { min-height: 130px; resize: vertical; }
    .btn-row { display: flex; gap: 10px; margin-top: 14px; align-items: center; flex-wrap: wrap; }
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
      padding: 2px 10px;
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
    .hint { font-size: 0.8rem; color: var(--muted); margin-top: 6px; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Opera Methyl — Code Generator Test UI</h1>
    <div class="sub">
      Test modular project generation via Demo Mode, Gemini API (Render cloud), or Local Browser (Gemini Pro web login).
    </div>

    <div class="grid">
      <div class="card">
        <label for="mode">Execution Mode</label>
        <select id="mode" onchange="toggleApiKey()">
          <option value="demo">Demo / Dry-Run Mode (Best for quick Render UI test)</option>
          <option value="api">Gemini API Mode (Works on Render with GEMINI_API_KEY)</option>
          <option value="browser_persistent">Local Browser Mode (Persistent Chrome — Mac/Local only)</option>
          <option value="browser_cdp">Local Browser CDP (Opera/Chrome port 9222 — Local only)</option>
        </select>

        <div id="apiFields" style="display:none;">
          <label for="apiKey">Gemini API Key (optional if set in Render Env)</label>
          <input id="apiKey" type="password" placeholder="AIza..." />
          <label for="model">Gemini Model</label>
          <input id="model" type="text" value="gemini-2.5-pro" />
        </div>

        <label for="projectName">Project Name (optional)</label>
        <input id="projectName" type="text" placeholder="my_awesome_app" />

        <label for="prompt">Kya banana hai? (Project Prompt)</label>
        <textarea id="prompt" placeholder="Example: Ek Python FastAPI todo app bnao JWT auth aur SQLite ke saath..."></textarea>

        <div class="btn-row">
          <button id="startBtn" onclick="startJob()">Generate Project</button>
          <span id="statusBadge" class="badge">idle</span>
        </div>
        <div class="hint">
          Note: Render cloud par interactive Google web login blocked hota hai, isliye Render test ke liye <b>Demo Mode</b> ya <b>Gemini API Mode</b> use karein.
        </div>
      </div>

      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong>Live Workflow Logs</strong>
          <a id="downloadLink" class="btn-link" href="#" style="display:none;">Download ZIP</a>
        </div>
        <pre id="logsBox">Ready. Prompt likh kar "Generate Project" dabayein.</pre>

        <strong>Generated Files</strong>
        <ul id="filesList" class="file-list"></ul>
      </div>
    </div>

    <div class="card" style="margin-top:16px;">
      <strong id="previewTitle">File Preview</strong>
      <pre id="filePreview">Kisi generated file par click karke code dekhein.</pre>
    </div>
  </div>

  <script>
    let activeJobId = null;
    let pollTimer = null;

    function toggleApiKey() {
      const mode = document.getElementById("mode").value;
      document.getElementById("apiFields").style.display = (mode === "api") ? "block" : "none";
    }

    async function startJob() {
      const prompt = document.getElementById("prompt").value.trim();
      if (!prompt) {
        alert("Please enter a prompt first.");
        return;
      }
      const mode = document.getElementById("mode").value;
      const projectName = document.getElementById("projectName").value.trim() || null;
      const apiKey = document.getElementById("apiKey").value.trim() || null;
      const model = document.getElementById("model").value.trim() || "gemini-2.5-pro";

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
          body: JSON.stringify({ prompt, project_name: projectName, mode, api_key: apiKey, model })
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

    is_cloud = bool(os.getenv("RENDER"))
    config = WorkflowConfig(headless=is_cloud)

    try:
        if req.mode == "demo":
            client = DemoTestClient()
            workflow = CodeGenerationWorkflow(client=client, config=config, log_fn=log)  # type: ignore[arg-type]
            project_dir = workflow.run_new_project(req.prompt, project_name_override=req.project_name)
        elif req.mode == "api":
            client = GeminiAPIClient(api_key=req.api_key, model=req.model)
            workflow = CodeGenerationWorkflow(client=client, config=config, log_fn=log)  # type: ignore[arg-type]
            project_dir = workflow.run_new_project(req.prompt, project_name_override=req.project_name)
        elif req.mode in ("browser_persistent", "browser_cdp"):
            if is_cloud:
                raise RuntimeError(
                    "Interactive Google browser login cannot run on Render cloud containers. "
                    "Use 'Demo Mode' or 'Gemini API Mode' on Render, or run locally on your Mac."
                )
            browser_mode = "cdp" if req.mode == "browser_cdp" else "persistent"
            with GeminiBrowserClient(config=config, mode=browser_mode) as client:
                client.ensure_ready()
                workflow = CodeGenerationWorkflow(client=client, config=config, log_fn=log)
                project_dir = workflow.run_new_project(req.prompt, project_name_override=req.project_name)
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
