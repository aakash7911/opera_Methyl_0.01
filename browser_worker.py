"""Dedicated single-thread Playwright worker so the Web UI can keep one persistent browser open."""

from __future__ import annotations

import gc
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from browser_client import GeminiBrowserClient, GeminiRateLimitError, load_saved_google_cookies
from config import WorkflowConfig
from workflow import CodeGenerationWorkflow


class BrowserWorker:
    """Runs all Playwright sync_api operations on a single persistent background thread."""

    def __init__(self) -> None:
        self._tasks: queue.Queue[tuple[Callable[[], Any], Future]] = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name="playwright-worker", daemon=True)
        self._client: GeminiBrowserClient | None = None
        self._active_chat_id: str | None = None
        self._turns_in_browser: int = 0
        self._thread.start()

    def _loop(self) -> None:
        while True:
            fn, fut = self._tasks.get()
            try:
                result = fn()
                fut.set_result(result)
            except BaseException as exc:
                fut.set_exception(exc)

    def _submit(self, fn: Callable[[], Any]) -> Any:
        if not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="playwright-worker", daemon=True)
            self._thread.start()
        fut: Future = Future()
        self._tasks.put((fn, fut))
        return fut.result()

    def open_browser(self, mode: str = "persistent") -> dict[str, Any]:
        """Launch or reuse the Chromium browser on Gemini."""

        def _op() -> dict[str, Any]:
            if self._client is None:
                cfg = WorkflowConfig()
                b_mode = "cdp" if mode == "browser_cdp" else "persistent"
                client = GeminiBrowserClient(config=cfg, mode=b_mode, interactive=False)
                client.connect()
                self._client = client
            logged_in = self._client.is_logged_in(timeout_ms=1500)
            return {
                "open": True,
                "logged_in": logged_in,
                "url": self._client.page.url,
            }

        return self._submit(_op)

    def status(self) -> dict[str, Any]:
        """Return whether the browser is open and logged into Gemini."""

        def _op() -> dict[str, Any]:
            if self._client is None:
                return {"open": False, "logged_in": False, "url": ""}
            logged_in = self._client.is_logged_in(timeout_ms=1000)
            return {
                "open": True,
                "logged_in": logged_in,
                "url": self._client.page.url,
            }

        return self._submit(_op)

    def close_browser(self) -> dict[str, bool]:
        def _op() -> dict[str, bool]:
            if self._client is not None:
                self._client.close()
                self._client = None
            return {"open": False}

        return self._submit(_op)

    def apply_cookies(self, raw_cookies: list[dict]) -> dict[str, Any]:
        """Apply user-provided Google session cookies to the active browser or prepare next launch."""

        def _op() -> dict[str, Any]:
            if self._client is None:
                return {"applied_live": False, "logged_in": False}
            ok = self._client.apply_cookies_and_reload(raw_cookies)
            return {"applied_live": True, "logged_in": ok}

        return self._submit(_op)

    def warmup(self) -> None:
        """Pre-launch and park Chromium permanently on Gemini so messages paste immediately."""

        def _op() -> None:
            if self._client is not None:
                return
            cfg = WorkflowConfig()
            client = GeminiBrowserClient(
                config=cfg,
                mode="persistent",
                interactive=False,
                log_fn=lambda msg: print(f"[WARMUP] {msg}", flush=True),
            )
            client.connect()
            client.ensure_ready()
            self._client = client
            self._turns_in_browser = 0
            print("[WARMUP] Chromium parked on Gemini and ready for instant paste!", flush=True)

        try:
            self._submit(_op)
        except Exception as exc:
            print(f"[WARMUP WARN] {exc}", flush=True)

    def run_project(
        self,
        prompt: str,
        project_name: str | None,
        log_fn: Callable[[str], None],
        mode: str = "browser_fast",
        on_project_dir: Callable[[Path], None] | None = None,
        on_stream_fn: Callable[[str], None] | None = None,
    ) -> Path:
        """Run code generation workflow using the browser session, then free headless RAM."""

        def _op() -> Path:
            cfg = WorkflowConfig()
            for attempt in (1, 2, 3):
                try:
                    if self._client is None:
                        b_mode = "cdp" if mode == "browser_cdp" else "persistent"
                        client = GeminiBrowserClient(
                            config=cfg,
                            mode=b_mode,
                            interactive=False,
                            log_fn=log_fn,
                            on_stream_fn=on_stream_fn,
                        )
                        client.connect()
                        self._client = client
                    else:
                        self._client.log_fn = log_fn
                        self._client.on_stream_fn = on_stream_fn

                    self._client.ensure_ready()
                    workflow = CodeGenerationWorkflow(
                        client=self._client,
                        config=self._client.config,
                        log_fn=log_fn,
                        on_project_dir=on_project_dir,
                    )
                    if mode == "browser_fast":
                        return workflow.run_fast_single_shot(prompt, project_name_override=project_name)
                    return workflow.run_new_project(prompt, project_name_override=project_name)
                except Exception as exc:
                    msg = str(exc).lower()
                    is_browser_crash = any(k in msg for k in ("crashed", "closed", "target", "disconnected"))
                    is_transient_gemini = (
                        "something went wrong" in msg
                        or "try your request again" in msg
                        or "encountered an error" in msg
                        or "could you try again" in msg
                    )
                    if attempt == 1 and (is_browser_crash or is_transient_gemini):
                        reason = "Browser interrupted" if is_browser_crash else "Gemini temporary error"
                        log_fn(f"[AUTO-RETRY] {reason} ({exc}). Fresh session me 3s baad retry kar rahe hain...")
                        if self._client is not None:
                            try:
                                self._client.close()
                            except Exception:
                                pass
                            self._client = None
                        gc.collect()
                        time.sleep(3.0)
                        continue
                    raise
                finally:
                    if self._client is not None and self._client.config.headless:
                        ram_mb = self._client.current_ram_mb()
                        if ram_mb is not None and ram_mb >= 455.0:
                            log_fn(f"[MEMORY] RAM={ram_mb:.0f}MB >= 455MB, resetting Chromium...")
                            self._client.close()
                            self._client = None
                            gc.collect()
                        else:
                            log_fn(f"[PARKED] Staying on Gemini ({f'ram={ram_mb:.0f}MB' if ram_mb else 'ram=n/a'}) for instant next prompt.")
            raise RuntimeError("Browser worker failed after auto-restart.")

        return self._submit(_op)

    def run_chat_turn(
        self,
        user_id: str,
        chat_id: str,
        user_message: str,
        storage,
        github_sync,
        log_fn: Callable[[str], None],
        on_project_dir: Callable[[Path], None] | None = None,
        on_stream_fn: Callable[[str], None] | None = None,
        attachment_names: list[str] | None = None,
        on_attachments: Callable[[list[dict]], None] | None = None,
    ) -> tuple[str, list[str]]:
        """Run one conversational chat+code+media turn inside the dedicated Playwright worker."""

        def _op() -> tuple[str, list[str]]:
            cfg = WorkflowConfig()
            for attempt in (1, 2, 3):
                succeeded = False
                retrying = False
                try:
                    if self._client is None:
                        client = GeminiBrowserClient(
                            config=cfg,
                            mode="persistent",
                            interactive=False,
                            log_fn=log_fn,
                            on_stream_fn=on_stream_fn,
                        )
                        client.connect()
                        self._client = client
                        self._turns_in_browser = 0
                    else:
                        self._client.log_fn = log_fn
                        self._client.on_stream_fn = on_stream_fn
                        cur_url = self._client.page.url or ""
                        if "gemini.google.com" not in cur_url:
                            self._client.page.goto(cfg.gemini_url, wait_until="domcontentloaded", timeout=30_000)
                            self._turns_in_browser = 0
                        elif self._turns_in_browser >= 1 or "/app/" in cur_url:
                            # Keep browser 100% stateless: never accumulate Gemini thread history in Chrome
                            self._client.new_chat()
                            self._turns_in_browser = 0
                    self._active_chat_id = chat_id

                    self._client.ensure_ready()
                    workflow = CodeGenerationWorkflow(
                        client=self._client,
                        config=self._client.config,
                        log_fn=log_fn,
                        on_project_dir=on_project_dir,
                    )
                    result = workflow.run_chat_turn(
                        user_id=user_id,
                        chat_id=chat_id,
                        user_message=user_message,
                        storage=storage,
                        github_sync=github_sync,
                        attachment_names=attachment_names,
                    )
                    out_atts = getattr(workflow, "last_output_attachments", [])
                    if on_attachments is not None and out_atts:
                        on_attachments(out_atts)
                    self._turns_in_browser += 1
                    succeeded = True
                    return result
                except Exception as exc:
                    msg = str(exc).lower()
                    is_crash = any(k in msg for k in ("crashed", "closed", "target", "disconnected"))
                    is_recoverable = is_crash or isinstance(exc, GeminiRateLimitError) or any(
                        k in msg
                        for k in (
                            "something went wrong",
                            "try your request again",
                            "encountered an error",
                            "could you try again",
                            "usage limit",
                            "reached your limit",
                            "too many requests",
                            "timed out",
                            "timeout",
                            "prompt box",
                            "nahi mila",
                            "nahi ho paya",
                            "session refresh",
                        )
                    )
                    ram_mb = self._client.current_ram_mb() if self._client is not None else None
                    # Soft in-browser session reset (~2s) unless browser crashed or RAM is near ceiling
                    if attempt < 3 and is_recoverable and not is_crash and self._client is not None and (ram_mb is None or ram_mb < 460.0):
                        log_fn(f"[AUTO-RETRY] {exc}. Refreshing page in open browser (~2s)...")
                        try:
                            if not load_saved_google_cookies() and self._client._context is not None:
                                self._client._context.clear_cookies()
                            self._client.page.goto(cfg.gemini_url, wait_until="domcontentloaded", timeout=30_000)
                            self._turns_in_browser = 0
                            retrying = True
                            continue
                        except Exception:
                            pass

                    if self._client is not None:
                        try:
                            self._client.close()
                        except Exception:
                            pass
                        self._client = None
                    gc.collect()
                    if attempt < 3 and is_recoverable:
                        log_fn(f"[AUTO-RETRY] {exc}. Restarting browser...")
                        time.sleep(0.5)
                        retrying = True
                        continue
                    raise
                finally:
                    # Do NOT close Chromium during an active in-browser retry!
                    if not retrying and self._client is not None and self._client.config.headless:
                        if not succeeded:
                            try:
                                self._client.close()
                            except Exception:
                                pass
                            self._client = None
                            gc.collect()
                        else:
                            # Stateless mode: clear in-tab Gemini conversation DOM immediately after copy/response
                            free_fn = getattr(self._client, "free_page_memory", None)
                            if callable(free_fn):
                                free_fn()
                            self._turns_in_browser = 0
                            gc.collect()
                            ram_mb = self._client.current_ram_mb()
                            if ram_mb is not None and ram_mb >= 350.0:
                                log_fn(f"[MEMORY] RAM={ram_mb:.0f}MB >= 350MB, restarting Chromium before OOM...")
                                self._client.close()
                                self._client = None
                                gc.collect()
                            else:
                                log_fn(
                                    f"[PARKED] Browser memory cleared & parked stateless "
                                    f"(ram={f'{ram_mb:.0f}MB' if ram_mb else 'n/a'})."
                                )
            raise RuntimeError("Chat worker failed after auto-retry.")

        return self._submit(_op)

    def ask_teacher_prompt(self, prompt: str) -> str:
        """Run one stateless teacher prompt in the background browser and free DOM memory immediately."""

        def _op() -> str:
            cfg = WorkflowConfig()
            teacher_log = lambda msg: print(f"[TEACHER] {msg}", flush=True)
            for attempt in (1, 2):
                succeeded = False
                try:
                    if self._client is None:
                        client = GeminiBrowserClient(
                            config=cfg,
                            mode="persistent",
                            interactive=False,
                            log_fn=teacher_log,
                        )
                        client.connect()
                        self._client = client
                        self._turns_in_browser = 0
                    else:
                        self._client.log_fn = teacher_log
                        cur_url = self._client.page.url or ""
                        if "gemini.google.com" not in cur_url:
                            self._client.page.goto(cfg.gemini_url, wait_until="domcontentloaded", timeout=30_000)
                        elif self._turns_in_browser >= 1 or "/app/" in cur_url:
                            self._client.new_chat()
                        self._turns_in_browser = 0

                    self._client.ensure_ready()
                    reply = self._client.ask(prompt)
                    succeeded = True
                    return (reply or "").strip()
                except Exception:
                    if self._client is not None:
                        try:
                            self._client.close()
                        except Exception:
                            pass
                        self._client = None
                    gc.collect()
                    if attempt == 1:
                        time.sleep(2.0)
                        continue
                    raise
                finally:
                    if self._client is not None and self._client.config.headless:
                        if not succeeded:
                            try:
                                self._client.close()
                            except Exception:
                                pass
                            self._client = None
                        else:
                            free_fn = getattr(self._client, "free_page_memory", None)
                            if callable(free_fn):
                                free_fn()
                            self._turns_in_browser = 0
                            ram_mb = self._client.current_ram_mb()
                            if ram_mb is not None and ram_mb >= 295.0:
                                teacher_log(f"[MEMORY] RAM={ram_mb:.0f}MB >= 295MB, closing teacher Chromium cleanly...")
                                self._client.close()
                                self._client = None
                        gc.collect()
            return ""

        return self._submit(_op)
