"""Playwright browser client for interacting with logged-in Gemini web UI."""

from __future__ import annotations

from collections.abc import Callable
import gc
import json
import os
from pathlib import Path
import sys
import time
from typing import Literal

from playwright.sync_api import Browser, BrowserContext, Locator, Page, Playwright, sync_playwright

from config import WorkflowConfig


BrowserMode = Literal["cdp", "persistent"]


class GeminiBrowserError(RuntimeError):
    """Base error raised for browser automation issues."""


class GeminiRateLimitError(GeminiBrowserError):
    """Raised when Gemini web UI shows a rate-limit or temporary capacity message."""


INPUT_SELECTORS = [
    'rich-textarea div.ql-editor[contenteditable="true"]',
    'div.ql-editor[contenteditable="true"]',
    'div[role="textbox"][contenteditable="true"]',
    'textarea[aria-label*="Enter a prompt" i]',
]

SEND_BUTTON_SELECTORS = [
    'button[aria-label*="Send message" i]',
    'button[aria-label="Send"]',
    'button.send-button',
    'button[mattooltip*="Send" i]',
]

STOP_BUTTON_SELECTORS = [
    'button[aria-label*="Stop generating" i]',
    'button[aria-label*="Stop response" i]',
    'button[mattooltip*="Stop" i]',
]

NEW_CHAT_SELECTORS = [
    'button[aria-label*="New chat" i]',
    'a[aria-label*="New chat" i]',
    '[data-test-id="new-chat-button"]',
]

RESPONSE_CONTAINER_SELECTORS = [
    "model-response",
    "message-content.model-response-text",
    "message-content",
]

REALISTIC_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

RATE_LIMIT_MARKERS = (
    "you've reached your limit",
    "usage limit",
    "too many requests",
    "something went wrong",
    "encountered an error",
    "could you try again",
    "try again later",
)

# JS snippet that converts the latest Gemini response DOM into clean Markdown,
# isolating <pre>/<code> blocks without UI chrome like "Copy code" labels.
EXTRACT_RESPONSE_JS = r"""
(selectors) => {
  let el = null;
  for (const sel of selectors) {
    const els = document.querySelectorAll(sel);
    if (els.length > 0) {
      el = els[els.length - 1];
      break;
    }
  }
  if (!el) return "";
  el = el.querySelector("message-content.model-response-text, message-content, .markdown") || el;

  function extractNode(node) {
    if (!node) return "";
    if (node.nodeType === Node.TEXT_NODE) {
      return node.textContent || "";
    }
    if (node.nodeType !== Node.ELEMENT_NODE) {
      return "";
    }

    const tag = node.tagName.toLowerCase();

    // Skip UI chrome buttons, icons, screen-reader labels, copy tooltips
    if (
      tag === "button" ||
      tag === "mat-icon" ||
      tag === "svg" ||
      node.getAttribute("aria-hidden") === "true" ||
      node.classList.contains("code-block-decoration") ||
      node.classList.contains("header-formatted")
    ) {
      return "";
    }

    // Handle Gemini's <code-block> custom component or standard <pre>
    if (tag === "code-block" || tag === "pre") {
      const codeEl = node.querySelector("code") || node.querySelector("pre") || node;
      let lang = "";
      const langSpan = node.querySelector(".code-block-decoration span, [data-test-id='code-language']");
      if (langSpan && langSpan.textContent) {
        lang = langSpan.textContent.trim().toLowerCase().replace(/[^a-z0-9_+-]/g, "");
      } else if (codeEl.className) {
        const m = String(codeEl.className).match(/language-([a-z0-9_+-]+)/i);
        if (m) lang = m[1].toLowerCase();
      }
      const codeText = codeEl.innerText || codeEl.textContent || "";
      return `\n\`\`\`${lang}\n${codeText.replace(/\n+$/, "")}\n\`\`\`\n`;
    }

    if (tag === "code" && (!node.parentElement || node.parentElement.tagName.toLowerCase() !== "pre")) {
      return "`" + (node.textContent || "") + "`";
    }
    if (tag === "br") {
      return "\n";
    }

    let out = "";
    if (tag === "li") {
      const parentTag = node.parentElement ? node.parentElement.tagName.toLowerCase() : "";
      if (parentTag === "ol") {
        const siblings = Array.from(node.parentElement.children).filter((c) => c.tagName.toLowerCase() === "li");
        const idx = siblings.indexOf(node) + 1;
        out += `${idx || 1}. `;
      } else {
        out += "- ";
      }
    } else if (/^h[1-6]$/.test(tag)) {
      out += "\n### ";
    }

    for (const child of node.childNodes) {
      out += extractNode(child);
    }

    if (tag === "p" || tag === "ul" || tag === "ol" || tag === "blockquote" || /^h[1-6]$/.test(tag)) {
      if (!out.endsWith("\n\n")) out = out.replace(/\n*$/, "\n\n");
    } else if (tag === "div" || tag === "li") {
      if (!out.endsWith("\n")) out += "\n";
    }
    return out;
  }

  return extractNode(el).replace(/\n{3,}/g, "\n\n").trim();
}
"""


def load_saved_google_cookies() -> list[dict]:
    """Load user-supplied Google session cookies from runtime auth store or GOOGLE_COOKIES_JSON env var."""
    candidates: list[str] = []
    env_raw = (os.getenv("GOOGLE_COOKIES_JSON") or "").strip()
    if env_raw:
        candidates.append(env_raw)
    auth_file = Path("/tmp/methyl_runtime_auth.json")
    if auth_file.is_file():
        try:
            data = json.loads(auth_file.read_text(encoding="utf-8"))
            if isinstance(data.get("cookies"), list) and data["cookies"]:
                return _normalize_playwright_cookies(data["cookies"])
        except Exception:
            pass
    for raw in candidates:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list) and parsed:
                return _normalize_playwright_cookies(parsed)
        except Exception:
            continue
    return []


def _normalize_playwright_cookies(raw_cookies: list[dict]) -> list[dict]:
    """Normalize Chrome/Cookie-Editor JSON cookies into Playwright `add_cookies` format."""
    cleaned: list[dict] = []
    for c in raw_cookies:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip()
        value = str(c.get("value") or "")
        domain = str(c.get("domain") or ".google.com").strip()
        if not name:
            continue
        item: dict = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": str(c.get("path") or "/"),
            "secure": bool(c.get("secure", True)),
            "httpOnly": bool(c.get("httpOnly", False)),
        }
        same_site = str(c.get("sameSite") or "").strip().lower()
        if same_site in ("strict", "lax", "none"):
            item["sameSite"] = same_site.capitalize()
        elif same_site == "no_restriction":
            item["sameSite"] = "None"
        cleaned.append(item)
    return cleaned


class GeminiBrowserClient:
    """Controls a visible logged-in browser session on gemini.google.com."""

    def __init__(
        self,
        config: WorkflowConfig,
        mode: BrowserMode = "persistent",
        interactive: bool = True,
        log_fn: Callable[[str], None] = print,
        on_stream_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.mode = mode
        self.interactive = interactive
        self.log_fn = log_fn
        self.on_stream_fn = on_stream_fn
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def __enter__(self) -> GeminiBrowserClient:
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    @property
    def page(self) -> Page:
        if self._page is None or self._page.is_closed():
            if self._context is not None and self._context.pages:
                self._page = self._find_or_open_gemini_page(self._context)
            else:
                raise GeminiBrowserError("Browser page is not initialized. Call connect() first.")
        return self._page

    def connect(self) -> None:
        """Connect over CDP to an existing Opera/Chrome or launch a persistent Chrome profile."""
        self.log_fn(
            f"[BROWSER 1/4] Starting Chromium (mode={self.mode}, headless={self.config.headless})..."
        )
        self._playwright = sync_playwright().start()

        if self.mode == "cdp":
            try:
                self._browser = self._playwright.chromium.connect_over_cdp(self.config.cdp_url)
            except Exception as exc:
                raise GeminiBrowserError(
                    f"Could not connect to browser at {self.config.cdp_url}. "
                    "Start Opera or Chrome with --remote-debugging-port=9222 first, "
                    "or use '--mode persistent'."
                ) from exc

            if not self._browser.contexts:
                raise GeminiBrowserError("Connected over CDP, but no open browser context was found.")
            self._context = self._browser.contexts[0]
            self._page = self._find_or_open_gemini_page(self._context)
            self._save_debug_screenshot()
            self.log_fn(f"[BROWSER 2/4] Page loaded -> URL: {self._page.url}")
        else:
            self.config.profile_dir.mkdir(parents=True, exist_ok=True)
            browser_args = ["--disable-blink-features=AutomationControlled"]
            if sys.platform.startswith("linux"):
                browser_args.extend(
                    [
                        "--no-sandbox",
                        "--no-zygote",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--disable-software-rasterizer",
                        "--disable-extensions",
                        "--disable-background-networking",
                        "--disable-default-apps",
                        "--disable-sync",
                        "--disable-breakpad",
                        "--disable-crash-reporter",
                        "--disable-component-update",
                        "--disable-domain-reliability",
                        "--disable-site-isolation-trials",
                        "--disable-features=IsolateOrigins,site-per-process,BackForwardCache,AudioServiceOutOfProcess,Translate,OptimizationHints,MediaRouter,PaintHolding,LazyFrameLoading",
                        "--enable-low-end-device-mode",
                        "--disable-gl-drawing-for-tests",
                        "--disable-canvas-aa",
                        "--disable-2d-canvas-clip-aa",
                        "--disable-smooth-scrolling",
                        "--disable-spellchecking",
                        "--mute-audio",
                        "--no-first-run",
                        "--renderer-process-limit=1",
                        "--disable-accelerated-2d-canvas",
                        "--blink-settings=imagesEnabled=false",
                        "--disk-cache-size=1",
                        "--media-cache-size=1",
                        "--js-flags=--max-old-space-size=64 --optimize-for-size",
                    ]
                )

            has_saved_cookies = (self.config.profile_dir / "Default" / "Cookies").exists()
            if self.config.headless and sys.platform.startswith("linux") and not has_saved_cookies:
                # Ephemeral context uses much less RAM/disk; use realistic desktop UA instead of HeadlessChrome
                self._browser = self._playwright.chromium.launch(headless=True, args=browser_args)
                self._context = self._browser.new_context(
                    viewport={"width": 1024, "height": 720},
                    user_agent=REALISTIC_UA,
                    locale="en-US",
                    timezone_id="Asia/Kolkata",
                    service_workers="block",
                )
            else:
                launch_kwargs = {
                    "user_data_dir": str(self.config.profile_dir),
                    "headless": self.config.headless,
                    "viewport": {"width": 1024, "height": 720} if self.config.headless else {"width": 1280, "height": 800},
                    "user_agent": REALISTIC_UA,
                    "locale": "en-US",
                    "args": browser_args,
                }
                if self.config.headless and sys.platform.startswith("linux"):
                    launch_kwargs["service_workers"] = "block"
                try:
                    if self.config.browser_channel and not sys.platform.startswith("linux"):
                        self._context = self._playwright.chromium.launch_persistent_context(
                            channel=self.config.browser_channel,
                            **launch_kwargs,
                        )
                    else:
                        self._context = self._playwright.chromium.launch_persistent_context(**launch_kwargs)
                except Exception:
                    self._context = self._playwright.chromium.launch_persistent_context(**launch_kwargs)

            try:
                self._context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
            except Exception:
                pass

            self._apply_saved_cookies(self._context)
            self._page = self._find_or_open_gemini_page(self._context)
            self.log_fn(f"[BROWSER 2/4] Page loaded -> URL: {self._page.url} ({self._mem_label()})")

    def _apply_saved_cookies(self, context: BrowserContext) -> None:
        cookies = load_saved_google_cookies()
        if not cookies:
            return
        try:
            context.add_cookies(cookies)
            self.log_fn(f"[AUTH] Loaded {len(cookies)} Google session cookie(s).")
        except Exception as exc:
            self.log_fn(f"[AUTH WARN] Could not load cookies: {exc}")

    def apply_cookies_and_reload(self, raw_cookies: list[dict]) -> bool:
        """Inject user-provided cookies into the live context and reload Gemini."""
        if self._context is None:
            return False
        cookies = _normalize_playwright_cookies(raw_cookies)
        if not cookies:
            return False
        self._context.add_cookies(cookies)
        self.page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=60_000)
        self._dismiss_guest_popups()
        return self.is_logged_in(timeout_ms=3000)

    def current_ram_mb(self) -> float | None:
        for path in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
            p = Path(path)
            if p.exists():
                try:
                    return int(p.read_text().strip()) / (1024 * 1024)
                except Exception:
                    pass
        return None

    def _mem_label(self) -> str:
        mb = self.current_ram_mb()
        return f"ram={mb:.0f}MB" if mb is not None else "ram=n/a"

    def _attach_low_ram_routes(self, context: BrowserContext) -> None:
        """Block images/fonts/media/telemetry on low-memory Linux headless containers."""
        if not (self.config.headless and sys.platform.startswith("linux")):
            return

        blocked_hosts = (
            "ogs.google.com",
            "fonts.googleapis.com",
            "fonts.gstatic.com",
            "www.googletagmanager.com",
            "www.google-analytics.com",
            "play.google.com",
        )

        def _handle_route(route) -> None:
            req = route.request
            url = req.url or ""
            if url.startswith(("blob:", "data:")):
                route.continue_()
                return
            if req.resource_type in ("image", "media", "font", "manifest", "ping"):
                route.abort()
                return
            if any(h in url for h in blocked_hosts):
                route.abort()
                return
            route.continue_()

        try:
            context.route("**/*", _handle_route)
            context.add_init_script(
                "const s=document.createElement('style');"
                "s.textContent='*,*::before,*::after{animation:none!important;transition:none!important;}';"
                "document.documentElement.appendChild(s);"
            )
        except Exception:
            pass

    def _find_or_open_gemini_page(self, context: BrowserContext) -> Page:
        self._attach_low_ram_routes(context)
        for existing in context.pages:
            if "gemini.google.com" in (existing.url or ""):
                existing.bring_to_front()
                return existing

        page = context.pages[0] if context.pages else context.new_page()
        page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=60_000)
        # Wait briefly until prompt editor renders instead of fixed sleeps
        for sel in INPUT_SELECTORS:
            try:
                page.locator(sel).first.wait_for(state="visible", timeout=2500)
                break
            except Exception:
                continue
        return page

    def close(self) -> None:
        """Close managed browser resources (never closes user's own CDP browser window)."""
        try:
            if self.mode == "persistent":
                if self._context is not None:
                    self._context.close()
                if self._browser is not None:
                    self._browser.close()
        finally:
            self._context = None
            self._browser = None
            self._page = None
            if self._playwright is not None:
                self._playwright.stop()
                self._playwright = None

    def _dismiss_guest_popups(self) -> bool:
        """Dismiss guest cookie/welcome/login-nudge dialogs (e.g. 'Not now', 'Stay signed out')."""
        clicked = False
        # Fast in-page button match by exact or visible text first (~3ms)
        try:
            clicked = bool(
                self.page.evaluate(
                    """() => {
                        const labels = [
                            'not now',
                            'stay signed out',
                            'no thanks',
                            'maybe later',
                            'dismiss',
                            'skip',
                            'got it',
                            'accept all',
                            'i agree',
                            'try gemini',
                        ];
                        const btns = Array.from(document.querySelectorAll('button, [role="button"]'));
                        for (const btn of btns) {
                            if (btn.offsetParent === null) continue;
                            const txt = (btn.innerText || btn.textContent || '').trim().toLowerCase();
                            if (labels.some((l) => txt === l || txt.startsWith(l))) {
                                btn.click();
                                return true;
                            }
                        }
                        const closeBtn = document.querySelector('[role="dialog"] button[aria-label*="Close" i], mat-dialog-container button[aria-label*="Close" i]');
                        if (closeBtn && closeBtn.offsetParent !== null) {
                            closeBtn.click();
                            return true;
                        }
                        return false;
                    }"""
                )
            )
        except Exception:
            clicked = False

        if clicked:
            self.log_fn("[BROWSER] Dismissed guest dialog ('Not now' / banner).")
            time.sleep(0.15)
            return True

        popup_selectors = [
            '[role="dialog"] button:has-text("Not now")',
            'button:has-text("Not now")',
            'button:has-text("Stay signed out")',
            'button:has-text("No thanks")',
            'button:has-text("Accept all")',
            'button:has-text("I agree")',
            'button:has-text("Got it")',
            'button:has-text("Try Gemini")',
        ]
        for selector in popup_selectors:
            try:
                loc = self.page.locator(selector).first
                if loc.count() > 0 and loc.is_visible():
                    self.log_fn(f"[BROWSER] Dismissing popup: {selector}")
                    loc.click(timeout=1200)
                    time.sleep(0.15)
                    return True
            except Exception:
                continue
        return False

    def is_logged_in(self, timeout_ms: int = 2000) -> bool:
        """Return True if Gemini chat prompt input is visible and not blocked on Google login."""
        url = self.page.url or ""
        if "accounts.google.com" in url:
            return False
        if self._find_first_visible(INPUT_SELECTORS, timeout_ms=timeout_ms) is not None:
            return True
        self._dismiss_guest_popups()
        return self._find_first_visible(INPUT_SELECTORS, timeout_ms=timeout_ms) is not None

    def ensure_ready(self) -> None:
        """Ensure Gemini prompt input is visible (guest mode or saved session), self-healing stuck sub-URLs."""
        while True:
            if self.is_logged_in(timeout_ms=3000):
                return

            if not self.interactive:
                # Attempt one self-heal reload to base Gemini URL if stuck on a stale conversation URL
                try:
                    self.page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=30_000)
                    if self.is_logged_in(timeout_ms=3000):
                        return
                except Exception:
                    pass
                self._save_debug_screenshot()
                raise GeminiBrowserError(
                    "Methyl engine abhi start nahi ho paya — kripya dubara try karein."
                )

            print("\n[ACTION REQUIRED] Browser window me check karein:")
            print("1) Apne Google account se Gemini me login karein.")
            print("2) Top/model dropdown se apna 'Pro' model select karein.")
            print("3) Agar koi captcha/verification aaye to khud complete karein.")
            input("Jab Gemini chat box ready dikhe, tab yahan ENTER dabayein... ")
            if "gemini.google.com" not in (self.page.url or ""):
                self.page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=60_000)

    def new_chat(self) -> None:
        """Reset conversation cleanly without risking an Angular click crash."""
        if self.config.headless or "gemini.google.com" not in (self.page.url or ""):
            self.page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=30_000)
            self.ensure_ready()
            return

        # On visible desktop browser, try lightweight in-page JS click first, then URL fallback
        clicked = False
        try:
            clicked = bool(
                self.page.evaluate(
                    """(sels) => {
                        for (const s of sels) {
                            const b = document.querySelector(s);
                            if (b && b.offsetParent !== null) {
                                b.click();
                                return true;
                            }
                        }
                        return false;
                    }""",
                    NEW_CHAT_SELECTORS,
                )
            )
        except Exception:
            clicked = False
        if clicked:
            time.sleep(0.25)
            if self._find_first_visible(INPUT_SELECTORS, timeout_ms=2000) is not None:
                return
        self.page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=30_000)
        self.ensure_ready()

    def free_page_memory(self) -> None:
        """Wipe in-tab Gemini conversation DOM/history so browser stores nothing and stays light."""
        try:
            self.page.evaluate(
                """() => {
                    try { sessionStorage.clear(); } catch (e) {}
                    try { document.body && (document.body.innerHTML = ''); } catch (e) {}
                }"""
            )
        except Exception:
            pass
        try:
            # Navigate cleanly back to fresh /app (drops old chat DOM in one single load)
            self.page.goto(self.config.gemini_url, wait_until="domcontentloaded", timeout=25_000)
            self.ensure_ready()
        except Exception as exc:
            self.log_fn(f"[MEMORY] Stateless browser reset warning: {exc}")

    def screenshot_bytes(self) -> bytes:
        """Capture PNG bytes of the current browser page for diagnostics."""
        return self.page.screenshot(type="png")

    def _save_debug_screenshot(self) -> None:
        try:
            Path("/tmp/opera_methyl_last.png").write_bytes(self.page.screenshot(type="png"))
        except Exception:
            pass

    def _is_guest_session(self) -> bool:
        """Detect whether the current Gemini page is unauthenticated (guest mode)."""
        if self.mode == "cdp" or load_saved_google_cookies():
            return False
        if (self.config.profile_dir / "Default" / "Cookies").exists():
            return False
        try:
            has_signin_cta = bool(
                self.page.evaluate(
                    """() => {
                        const els = document.querySelectorAll('a, button');
                        for (const el of els) {
                            if (el.offsetParent === null) continue;
                            const t = (el.innerText || '').trim().toLowerCase();
                            if (t === 'sign in' || t === 'log in') return true;
                        }
                        return false;
                    }"""
                )
            )
            if has_signin_cta:
                return True
        except Exception:
            pass
        return bool(self.config.headless and sys.platform.startswith("linux"))

    def _try_attach_images(self, image_paths: list[Path]) -> bool:
        """Attempt to attach local photos inside Gemini prompt box when logged in; skip in guest mode to avoid composer freezes."""
        existing_paths = [str(p) for p in image_paths if p.exists()]
        if not existing_paths:
            return False
        if self._is_guest_session():
            self.log_fn("[BROWSER] Guest session — using Methyl local vision/OCR analysis instead of browser file upload.")
            return False
        try:
            file_inputs = self.page.locator('input[type="file"]')
            if file_inputs.count() == 0:
                upload_btn = self._find_first_visible(
                    [
                        'button[aria-label*="Upload" i]',
                        'button[aria-label*="Add files" i]',
                        'button[mattooltip*="Add files" i]',
                        'button[aria-label*="Insert image" i]',
                    ],
                    timeout_ms=600,
                )
                if upload_btn is not None:
                    upload_btn.click()
                    time.sleep(0.25)
                    if self._dismiss_guest_popups() or self._detect_sign_in_wall():
                        try:
                            self.page.keyboard.press("Escape")
                        except Exception:
                            pass
                        self._dismiss_guest_popups()
                        self.log_fn("[BROWSER] Guest mode upload requires Google login; using Methyl local analysis + editor.")
                        return False

            if self.page.locator('input[type="file"]').count() == 0:
                self.log_fn("[BROWSER] No Gemini file input in current session; using Methyl local analysis + editor.")
                return False

            self.page.locator('input[type="file"]').first.set_input_files(existing_paths)
            time.sleep(0.5)
            if self._dismiss_guest_popups() or self._detect_sign_in_wall():
                try:
                    self.page.keyboard.press("Escape")
                except Exception:
                    pass
                self._dismiss_guest_popups()
                self.log_fn("[BROWSER] Gemini requested sign-in for file upload; using Methyl local analysis + editor.")
                return False
            self.log_fn(f"[BROWSER] Attached {len(existing_paths)} photo(s) directly into Gemini.")
            return True
        except Exception as exc:
            self.log_fn(f"[BROWSER] Native image attach skipped ({exc}); using Methyl local analysis + editor.")
            return False

    def _fast_atomic_send(self, prompt: str) -> tuple[bool, int]:
        """Find editor, count responses, paste prompt, and click Send in ONE single CDP call."""
        try:
            res = self.page.evaluate(
                """([inputSels, sendSels, respSels, value]) => {
                    const dlg = document.querySelector('[role="dialog"], mat-dialog-container');
                    let dialogDismissed = false;
                    if (dlg && dlg.offsetParent !== null) {
                        const dismissLabels = ['not now', 'stay signed out', 'no thanks', 'maybe later', 'dismiss', 'got it'];
                        for (const b of dlg.querySelectorAll('button, [role="button"]')) {
                            const t = (b.innerText || b.textContent || '').trim().toLowerCase();
                            if (dismissLabels.some((l) => t === l || t.startsWith(l))) {
                                b.click();
                                dialogDismissed = true;
                                break;
                            }
                        }
                    }

                    let el = null;
                    for (const s of inputSels) {
                        const cand = document.querySelector(s);
                        if (cand && cand.offsetParent !== null) {
                            el = cand;
                            break;
                        }
                    }
                    if (!el) return { ok: false, beforeCount: 0, pastedLen: 0, sentNow: false };

                    let beforeCount = 0;
                    for (const s of respSels) {
                        const n = document.querySelectorAll(s).length;
                        if (n > 0) {
                            beforeCount = n;
                            break;
                        }
                    }

                    el.focus();
                    if (el.tagName && el.tagName.toLowerCase() === 'textarea') {
                        el.value = value;
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                    } else {
                        if ((el.innerText || '').trim().length > 0) {
                            const sel = window.getSelection();
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            sel.removeAllRanges();
                            sel.addRange(range);
                        }
                        document.execCommand('insertText', false, value);
                        if (!(el.innerText || '').trim()) {
                            el.innerText = value;
                            el.dispatchEvent(new InputEvent('input', { bubbles: true, data: value, inputType: 'insertText' }));
                        }
                    }
                    const pastedLen = (el.innerText || el.value || '').trim().length;

                    let sentNow = false;
                    if (pastedLen > 0) {
                        for (const s of sendSels) {
                            const btn = document.querySelector(s);
                            if (btn && btn.offsetParent !== null && !btn.disabled && btn.getAttribute('aria-disabled') !== 'true') {
                                btn.click();
                                sentNow = true;
                                break;
                            }
                        }
                    }
                    return { ok: true, beforeCount, pastedLen, sentNow, dialogDismissed };
                }""",
                [INPUT_SELECTORS, SEND_BUTTON_SELECTORS, RESPONSE_CONTAINER_SELECTORS, prompt],
            )
            if isinstance(res, dict) and res.get("ok") and int(res.get("pastedLen") or 0) > 0:
                if res.get("dialogDismissed"):
                    time.sleep(0.22)
                # Verify whether synchronous JS click cleared the box; if not, use trusted Playwright click/Enter
                time.sleep(0.18)
                still_unsent = self._input_char_len()
                if res.get("sentNow") and not res.get("dialogDismissed") and still_unsent == 0:
                    self.log_fn(f"[BROWSER] Atomic paste+send ({res['pastedLen']} chars)...")
                    return True, int(res.get("beforeCount") or 0)

                self._dismiss_guest_popups()
                send_loc = self._find_first_visible(SEND_BUTTON_SELECTORS, timeout_ms=900)
                if send_loc is not None:
                    for _ in range(3):
                        try:
                            if send_loc.is_enabled() and (send_loc.get_attribute("aria-disabled") or "").lower() != "true":
                                send_loc.click(timeout=1500)
                                time.sleep(0.22)
                                if self._input_char_len() == 0:
                                    self.log_fn(f"[BROWSER] Trusted paste+send ({res['pastedLen']} chars)...")
                                    return True, int(res.get("beforeCount") or 0)
                        except Exception:
                            pass
                        time.sleep(0.15)
                try:
                    self.page.keyboard.press("Enter")
                    time.sleep(0.25)
                    if self._input_char_len() > 0:
                        send_retry = self._find_first_visible(SEND_BUTTON_SELECTORS, timeout_ms=400)
                        if send_retry is not None:
                            send_retry.click(timeout=1200)
                            time.sleep(0.2)
                    self.log_fn(f"[BROWSER] Atomic paste+Enter ({res['pastedLen']} chars)...")
                    return True, int(res.get("beforeCount") or 0)
                except Exception:
                    pass
        except Exception:
            pass
        return False, 0

    def ask(self, prompt: str, image_paths: list[Path] | None = None) -> str:
        """Send a prompt (and optional images) to Gemini and wait for the complete response text."""
        if not image_paths:
            sent, before_count = self._fast_atomic_send(prompt)
            if sent:
                return self._wait_for_response(before_count)

        input_loc = self._find_first_visible(INPUT_SELECTORS, timeout_ms=2500)
        if input_loc is None:
            self.ensure_ready()
            input_loc = self._find_first_visible(INPUT_SELECTORS, timeout_ms=3000)
        if input_loc is None:
            self._save_debug_screenshot()
            raise GeminiBrowserError("Gemini prompt input box was not found on the page.")

        if image_paths:
            self._try_attach_images(image_paths)

        before_count = self._response_count()
        self.log_fn(f"[BROWSER] Sending prompt ({len(prompt)} chars)...")
        self._fill_rich_input(input_loc, prompt)
        self._submit_prompt(input_loc)

        return self._wait_for_response(before_count)

    def _fill_rich_input(self, input_loc: Locator, text: str) -> None:
        """Instant single-shot paste into Gemini's editor with keyboard fallback."""
        current_val = 0
        try:
            input_loc.click()
            current_val = int(
                input_loc.evaluate(
                    """(el, value) => {
                        el.focus();
                        if (el.tagName && el.tagName.toLowerCase() === 'textarea') {
                            el.value = value;
                            el.dispatchEvent(new Event('input', { bubbles: true }));
                            return (el.value || '').trim().length;
                        }
                        if ((el.innerText || '').trim().length > 0) {
                            const sel = window.getSelection();
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            sel.removeAllRanges();
                            sel.addRange(range);
                        }
                        document.execCommand('insertText', false, value);
                        if (!(el.innerText || '').trim()) {
                            el.innerText = value;
                            el.dispatchEvent(new InputEvent('input', { bubbles: true, data: value, inputType: 'insertText' }));
                        }
                        return (el.innerText || '').trim().length;
                    }""",
                    text,
                    timeout=5000,
                )
                or 0
            )
        except Exception:
            current_val = 0

        if current_val == 0:
            self.log_fn("[BROWSER] Instant paste empty, falling back to keyboard insert_text...")
            input_loc.click()
            self.page.keyboard.press("ControlOrMeta+a")
            self.page.keyboard.press("Backspace")
            for i in range(0, len(text), 1500):
                self.page.keyboard.insert_text(text[i : i + 1500])
            time.sleep(0.05)
            try:
                current_val = len((input_loc.inner_text() or "").strip())
            except Exception:
                current_val = 0

        self.log_fn(f"[BROWSER] Pasted prompt ({current_val} chars) into Gemini box.")

    def _submit_prompt(self, input_loc: Locator) -> None:
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            send_btn = self._find_first_visible(SEND_BUTTON_SELECTORS, timeout_ms=250)
            if send_btn is not None:
                aria_disabled = (send_btn.get_attribute("aria-disabled") or "").lower()
                if send_btn.is_enabled() and aria_disabled != "true":
                    send_btn.click()
                    self.log_fn("[BROWSER] Clicked Send button. Waiting for Gemini...")
                    return
            time.sleep(0.1)

        # Fallback: Enter key inside prompt input
        input_loc.press("Enter")
        self.log_fn("[BROWSER] Pressed Enter to submit. Waiting for Gemini...")

    def _detect_sign_in_wall(self) -> str | None:
        url = self.page.url or ""
        if "accounts.google.com" in url:
            return f"Redirected to Google Sign-In ({url})"
        for sel in ('[role="dialog"]', "mat-dialog-container"):
            try:
                loc = self.page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    # Dismiss soft guest nudges ("Not now", "Stay signed out", etc.) and allow fade-out
                    if self._dismiss_guest_popups():
                        time.sleep(0.25)
                        if loc.count() == 0 or not loc.is_visible():
                            return None
                    txt = (loc.inner_text() or "").strip().replace("\n", " ")[:180]
                    if txt:
                        return f"Dialog shown: {txt}"
            except Exception:
                continue
        return None

    def _wait_for_response(self, before_count: int) -> str:
        start_time = time.monotonic()
        deadline = start_time + self.config.response_timeout_sec
        start_deadline = start_time + self.config.response_start_timeout_sec
        last_text = ""
        streamed_len = 0
        last_stream_len = -1
        last_stream_change = start_time
        empty_stream_since: float | None = None
        stable_hits = 0
        response_started = False
        saw_stop_button = False
        last_heartbeat = start_time
        last_wall_check = start_time
        logged_stall_diag = False

        while time.monotonic() < deadline:
            now = time.monotonic()
            elapsed = int(now - start_time)
            current_count, stop_visible, preview = self._poll_response_state()

            # Check inline snackbar / error alert / unsent box early if stalled with 0 chars
            if len(preview) == 0 and elapsed >= 5 and not logged_stall_diag:
                diag = self._inline_alert_diagnostic()
                if diag:
                    low_diag = diag.lower()
                    if any(m in low_diag for m in RATE_LIMIT_MARKERS):
                        self._save_debug_screenshot()
                        raise GeminiRateLimitError(f"Gemini inline alert: {diag}")
                    if diag.startswith("unsent_box_chars="):
                        self._dismiss_guest_popups()
                        send_retry = self._find_first_visible(SEND_BUTTON_SELECTORS, timeout_ms=300)
                        if send_retry is not None:
                            try:
                                send_retry.click(timeout=1200)
                            except Exception:
                                pass
                        else:
                            try:
                                self.page.keyboard.press("Enter")
                            except Exception:
                                pass
                    logged_stall_diag = True
                    self.log_fn(f"[BROWSER DIAG] {elapsed}s | {diag}")

            # Track 0-char streaming stalls across ALL container counts (wait 32s for slow CPU first token)
            if stop_visible and len(preview) == 0:
                if empty_stream_since is None:
                    empty_stream_since = now
                elif (now - empty_stream_since) >= 32.0:
                    self._save_debug_screenshot()
                    raise GeminiRateLimitError(
                        f"Gemini stalled with 0 chars while streaming ({int(now - empty_stream_since)}s)."
                    )
            elif len(preview) > 0:
                empty_stream_since = None

            if current_count > before_count:
                if not response_started:
                    self.log_fn(f"[BROWSER 4/4] Gemini response started streaming (after {elapsed}s)...")
                response_started = True

                if stop_visible:
                    saw_stop_button = True
                    streamed_len = len(preview)
                    if streamed_len != last_stream_len:
                        last_stream_len = streamed_len
                        last_stream_change = now
                        if self.on_stream_fn is not None and preview:
                            self.on_stream_fn(preview)
                    if streamed_len > 0:
                        empty_stream_since = None
                    elif empty_stream_since is None:
                        empty_stream_since = now

                    if now - last_heartbeat >= 5.0:
                        self.log_fn(
                            f"[BROWSER WAIT] {elapsed}s elapsed | responses={before_count}->{current_count} "
                            f"| streaming={stop_visible} | chars={streamed_len} "
                            f"| {self._mem_label()} | url={self.page.url}"
                        )
                        last_heartbeat = now

                    # Break out quickly if Gemini stalls emitting 0 chars while spinner/stop lingers
                    if streamed_len == 0 and empty_stream_since is not None and (now - empty_stream_since) >= 32.0:
                        self._save_debug_screenshot()
                        raise GeminiRateLimitError(
                            f"Gemini stalled with 0 chars while streaming ({int(now - empty_stream_since)}s)."
                        )

                    # If Gemini UI stops advancing for 8s while stop button lingers, finalize with full extraction
                    if streamed_len > 0 and (now - last_stream_change) < 8.0:
                        stable_hits = 0
                        time.sleep(self.config.poll_interval_sec)
                        continue
                    elif streamed_len == 0:
                        stable_hits = 0
                        time.sleep(self.config.poll_interval_sec)
                        continue

                current_text = self._extract_latest_response_text()

                if current_text:
                    lowered = current_text.lower()
                    if len(current_text) < 350 and any(marker in lowered for marker in RATE_LIMIT_MARKERS):
                        self._save_debug_screenshot()
                        raise GeminiRateLimitError(
                            f"Gemini returned a limit/error message: {current_text.strip()}"
                        )
                    if self.on_stream_fn is not None:
                        self.on_stream_fn(current_text)

                if now - last_heartbeat >= 5.0:
                    self.log_fn(
                        f"[BROWSER WAIT] {elapsed}s elapsed | responses={before_count}->{current_count} "
                        f"| streaming={stop_visible} | chars={len(current_text) or streamed_len} "
                        f"| {self._mem_label()} | url={self.page.url}"
                    )
                    last_heartbeat = now

                if current_text:
                    # If Stop button already appeared and disappeared, streaming is done — return immediately
                    if saw_stop_button and not stop_visible:
                        self.log_fn(f"[BROWSER DONE] Response complete ({len(current_text)} chars in {elapsed}s).")
                        return current_text

                    if current_text == last_text:
                        stable_hits += 1
                    else:
                        stable_hits = 0
                        last_text = current_text

                    if stable_hits >= self.config.stable_checks_required:
                        self.log_fn(f"[BROWSER DONE] Response complete ({len(current_text)} chars in {elapsed}s).")
                        if self.config.delay_between_prompts_sec > 0:
                            time.sleep(self.config.delay_between_prompts_sec)
                        return current_text
                else:
                    last_text = current_text
                    stable_hits = 0
            elif not response_started:
                if now - last_heartbeat >= 5.0:
                    self.log_fn(
                        f"[BROWSER WAIT] {elapsed}s elapsed | responses={before_count}->{current_count} "
                        f"| streaming={stop_visible} | chars=0 "
                        f"| {self._mem_label()} | url={self.page.url}"
                    )
                    last_heartbeat = now
                if now - last_wall_check >= 0.6:
                    last_wall_check = now
                    wall = self._detect_sign_in_wall()
                    if wall:
                        self._save_debug_screenshot()
                        raise GeminiBrowserError(
                            "Methyl session refresh ho raha hai — kripya ek baar dubara bhejein."
                        )
                if now > start_deadline:
                    self._save_debug_screenshot()
                    raise GeminiBrowserError(
                        f"Methyl response timeout ({self.config.response_start_timeout_sec}s). Kripya dubara try karein."
                    )
                time.sleep(self.config.poll_interval_sec)
                continue

            time.sleep(self.config.poll_interval_sec)

        self._save_debug_screenshot()
        fallback = (self._extract_latest_response_text() or last_text).strip()
        if fallback:
            self.log_fn(f"[BROWSER WARN] Timeout reached, returning partial response ({len(fallback)} chars).")
            return fallback
        raise GeminiBrowserError(
            f"Timed out after {self.config.response_timeout_sec}s waiting for Gemini response."
        )

    def _response_count(self) -> int:
        try:
            return int(
                self.page.evaluate(
                    """(sels) => {
                        for (const s of sels) {
                            const n = document.querySelectorAll(s).length;
                            if (n > 0) return n;
                        }
                        return 0;
                    }""",
                    RESPONSE_CONTAINER_SELECTORS,
                )
                or 0
            )
        except Exception:
            return 0

    def _response_char_len(self) -> int:
        try:
            return int(
                self.page.evaluate(
                    """(sels) => {
                        for (const s of sels) {
                            const els = document.querySelectorAll(s);
                            if (els.length > 0) {
                                return (els[els.length - 1].textContent || "").length;
                            }
                        }
                        return 0;
                    }""",
                    RESPONSE_CONTAINER_SELECTORS,
                )
                or 0
            )
        except Exception:
            return 0

    def _input_char_len(self) -> int:
        try:
            return int(
                self.page.evaluate(
                    """(sels) => {
                        for (const s of sels) {
                            const el = document.querySelector(s);
                            if (el && el.offsetParent !== null) {
                                return (el.innerText || el.value || '').trim().length;
                            }
                        }
                        return 0;
                    }""",
                    INPUT_SELECTORS,
                )
                or 0
            )
        except Exception:
            return 0

    def _inline_alert_diagnostic(self) -> str:
        """Inspect Gemini alerts/snackbars/unsent input if response stays at 0 chars."""
        try:
            res = self.page.evaluate(
                """() => {
                    const els = document.querySelectorAll('[role="alert"], mat-snack-bar-container, simple-snack-bar, .error-message');
                    for (const el of els) {
                        const t = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
                        if (t) return 'alert=' + t.slice(0, 140);
                    }
                    const ta = document.querySelector('rich-textarea div.ql-editor, div[role="textbox"]');
                    const leftLen = ta ? (ta.innerText || '').trim().length : -1;
                    return leftLen > 0 ? 'unsent_box_chars=' + leftLen : '';
                }"""
            )
            return str(res or "")
        except Exception:
            return ""

    def _poll_response_state(self) -> tuple[int, bool, str]:
        """Single atomic JS call returning (response_count, stop_visible, raw_preview)."""
        try:
            res = self.page.evaluate(
                """([respSels, stopSels]) => {
                    let count = 0;
                    let preview = "";
                    for (const s of respSels) {
                        const els = document.querySelectorAll(s);
                        if (els.length > 0) {
                            count = els.length;
                            const root = els[els.length - 1];
                            const target = root.querySelector("message-content.model-response-text, message-content, .markdown") || root;
                            preview = target.textContent || "";
                            break;
                        }
                    }
                    let stopVisible = false;
                    for (const s of stopSels) {
                        const btn = document.querySelector(s);
                        if (btn && btn.offsetParent !== null) {
                            stopVisible = true;
                            break;
                        }
                    }
                    preview = preview.replace(/\\n*\\(?Tip:\\s*Signing in to a Google Account[\\s\\S]*$/i, "").trim();
                    return [count, stopVisible, preview];
                }""",
                [RESPONSE_CONTAINER_SELECTORS, STOP_BUTTON_SELECTORS],
            )
            if isinstance(res, list) and len(res) == 3:
                return int(res[0] or 0), bool(res[1]), str(res[2] or "")
        except Exception as exc:
            msg = str(exc).lower()
            if any(k in msg for k in ("crashed", "closed", "target", "disconnected")):
                raise GeminiBrowserError(f"Target crashed during response poll: {exc}") from exc
        return 0, False, ""

    def _extract_fast_stream_preview(self) -> str:
        """Zero-layout textContent read for live UI streaming without Blink CSS reflow."""
        try:
            return (
                self.page.evaluate(
                    """(sels) => {
                        for (const s of sels) {
                            const els = document.querySelectorAll(s);
                            if (els.length > 0) {
                                const root = els[els.length - 1];
                                const target = root.querySelector("message-content.model-response-text, message-content, .markdown") || root;
                                return target.textContent || "";
                            }
                        }
                        return "";
                    }""",
                    RESPONSE_CONTAINER_SELECTORS,
                )
                or ""
            )
        except Exception:
            return ""

    def _extract_latest_response_text(self) -> str:
        try:
            return self.page.evaluate(EXTRACT_RESPONSE_JS, RESPONSE_CONTAINER_SELECTORS) or ""
        except Exception:
            return ""

    def _find_first_visible(self, selectors: list[str], timeout_ms: int = 1000) -> Locator | None:
        end_time = time.monotonic() + (timeout_ms / 1000.0)
        while time.monotonic() <= end_time:
            for selector in selectors:
                loc = self.page.locator(selector).first
                try:
                    if loc.count() > 0 and loc.is_visible():
                        return loc
                except Exception:
                    continue
            time.sleep(0.15)
        return None
