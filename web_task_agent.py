"""Interactive Web Agent: fast HTTP fetch + Playwright popup dismissal, user-provided login, copy/extract & file downloads."""

from __future__ import annotations

import gc
import html
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from document_utils import extract_document_text
from storage import UserProjectStorage, sanitize_id

URL_RE = re.compile(r"(https?://[^\s<>'\"`]+|www\.[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s<>'\"`]*)?)", re.IGNORECASE)

CAPTCHA_MARKERS = (
    "g-recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "verify you are human",
    "i am not a robot",
    "just a moment...",
    "checking your browser before accessing",
    "challenge-platform",
)

OTP_2FA_MARKERS = (
    "two-factor",
    "2-step verification",
    "enter verification code",
    "one-time password",
    "enter otp",
    "authenticator app",
)

WEB_ACTION_KEYWORDS = (
    "website",
    "web",
    "site",
    "link",
    "url",
    "page",
    "portal",
    "information",
    "info",
    "data",
    "nikaal",
    "nikal",
    "lao",
    "laao",
    "le aao",
    "download",
    "dwload",
    "copy",
    "padh",
    "check",
    "dekh",
    "batao",
    "btao",
    "login",
    "loging",
    "khol",
    "open",
    "scrape",
    "fetch",
)


@dataclass
class PendingWebTask:
    user_id: str
    chat_id: str
    url: str
    instruction: str
    awaiting: str = "credentials"


_PENDING_LOCK = threading.Lock()
_PENDING_TASKS: dict[tuple[str, str], PendingWebTask] = {}


def set_pending_web_task(user_id: str, chat_id: str, task: PendingWebTask | None) -> None:
    key = (sanitize_id(user_id, "default"), sanitize_id(chat_id, "chat"))
    with _PENDING_LOCK:
        if task is None:
            _PENDING_TASKS.pop(key, None)
        else:
            _PENDING_TASKS[key] = task


def get_pending_web_task(user_id: str, chat_id: str) -> PendingWebTask | None:
    key = (sanitize_id(user_id, "default"), sanitize_id(chat_id, "chat"))
    with _PENDING_LOCK:
        return _PENDING_TASKS.get(key)


def extract_target_url(text: str) -> str | None:
    m = URL_RE.search(text or "")
    if not m:
        return None
    raw = m.group(1).rstrip(".,);!?\"'")
    if raw.lower().startswith("www."):
        return "https://" + raw
    return raw


def detect_web_task_intent(text: str, *, user_id: str = "default", chat_id: str = "chat") -> dict[str, Any] | None:
    """Detect whether the user wants Methyl to inspect/act on an external website or continue login."""
    pending = get_pending_web_task(user_id, chat_id)
    if pending is not None:
        creds = parse_credentials_from_reply(text)
        if creds is not None:
            return {"mode": "resume_login", "task": pending, "credentials": creds}
        if any(w in (text or "").lower() for w in ("cancel", "chhodo", "rehne do", "band karo", "stop")):
            set_pending_web_task(user_id, chat_id, None)
            return None

    url = extract_target_url(text)
    if not url:
        return None
    low = (text or "").lower()
    # Skip Gemini internal URLs or search-only prompts without action cues if not web task
    if "gemini.google.com" in url.lower():
        return None
    if any(k in low for k in WEB_ACTION_KEYWORDS) or url.lower().startswith("http"):
        return {"mode": "new", "url": url, "instruction": text.strip()}
    return None


def parse_credentials_from_reply(text: str) -> tuple[str, str] | None:
    """Extract user-supplied (username/id, password) cleanly without logging or persisting passwords."""
    raw = (text or "").strip()
    if not raw:
        return None

    m = re.search(
        r"(?:id|user(?:name)?|email|login)\s*[:=]\s*([^\s,;]+).*?(?:pass(?:word)?|pwd)\s*[:=]\s*([^\s,;]+)",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m:
        return m.group(1).strip(), m.group(2).strip()

    m_rev = re.search(
        r"(?:pass(?:word)?|pwd)\s*[:=]\s*([^\s,;]+).*?(?:id|user(?:name)?|email|login)\s*[:=]\s*([^\s,;]+)",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m_rev:
        return m_rev.group(2).strip(), m_rev.group(1).strip()

    # "username / password" or two non-empty lines
    if "/" in raw and "\n" not in raw and len(raw) < 120:
        parts = [p.strip() for p in raw.split("/", 1)]
        if len(parts) == 2 and parts[0] and parts[1] and "http" not in raw.lower():
            return parts[0], parts[1]

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(lines) == 2 and len(lines[0]) <= 80 and len(lines[1]) <= 80:
        return lines[0], lines[1]

    return None


def redact_credentials(text: str, password: str) -> str:
    """Mask raw password before saving conversation history or logs to disk/GitHub."""
    if not password:
        return text
    return text.replace(password, "********")


def _strip_html_to_text(raw_html: str) -> str:
    no_script = re.sub(r"<(script|style|noscript|svg)[^>]*>[\s\S]*?</\1>", " ", raw_html, flags=re.IGNORECASE)
    no_tags = re.sub(r"<[^>]+>", " ", no_script)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def _extract_links_from_html(base_url: str, raw_html: str) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([\s\S]*?)</a>', raw_html, flags=re.IGNORECASE):
        href = urllib.parse.urljoin(base_url, html.unescape(m.group(1).strip()))
        label = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))).strip()
        if href.startswith(("http://", "https://")) and label:
            links.append({"label": label[:80], "url": href})
        if len(links) >= 25:
            break
    return links


def fast_http_probe(url: str, *, timeout_sec: float = 10.0) -> dict[str, Any]:
    """Ultra-fast non-browser fetch for public pages or direct file downloads."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            final_url = resp.geturl()
            ctype = (resp.headers.get("Content-Type") or "").lower()
            cd = resp.headers.get("Content-Disposition") or ""
            raw_bytes = resp.read(6 * 1024 * 1024)
            is_html = "text/html" in ctype or "application/xhtml" in ctype
            if not is_html:
                name_m = re.search(r'filename="?([^";]+)"?', cd)
                fname = name_m.group(1) if name_m else (Path(urllib.parse.urlparse(final_url).path).name or "downloaded_file.bin")
                return {
                    "ok": True,
                    "kind": "binary",
                    "url": final_url,
                    "content_type": ctype,
                    "filename": fname,
                    "bytes": raw_bytes,
                }
            html_str = raw_bytes.decode("utf-8", errors="replace")
            low_html = html_str.lower()
            has_captcha = any(m in low_html for m in CAPTCHA_MARKERS)
            has_password = bool(re.search(r'<input[^>]+type=["\']password["\']', low_html))
            text = _strip_html_to_text(html_str)
            links = _extract_links_from_html(final_url, html_str)
            return {
                "ok": True,
                "kind": "html",
                "url": final_url,
                "has_captcha": has_captcha,
                "has_password": has_password,
                "text": text,
                "links": links,
                "raw_len": len(html_str),
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _wants_file_download(instruction: str) -> bool:
    low = (instruction or "").lower()
    return any(k in low for k in ("download", "dwload", "file lao", "pdf", "photo lao", "image lao", "zip", "le aao"))


def _save_downloaded_attachment(
    storage: UserProjectStorage,
    user_id: str,
    chat_id: str,
    filename: str,
    raw_bytes: bytes,
) -> dict[str, Any]:
    STORAGE_MAX = 12 * 1024 * 1024
    if len(raw_bytes) > STORAGE_MAX:
        raw_bytes = raw_bytes[:STORAGE_MAX]
    STORAGE_REC = storage.save_attachment(user_id, chat_id, filename, raw_bytes, source="web_download")
    uid = sanitize_id(user_id, "default")
    cid = sanitize_id(chat_id, "chat")
    STORAGE_REC["url"] = (
        f"/api/chats/{urllib.parse.quote(cid)}/attachment"
        f"?user_id={urllib.parse.quote(uid)}&path={urllib.parse.quote(STORAGE_REC['name'])}"
    )
    return STORAGE_REC


def _format_extracted_summary(url: str, title: str, text: str, links: list[dict[str, str]], instruction: str) -> str:
    clean_text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(clean_text) > 1600:
        clean_text = clean_text[:1600] + "..."
    parts = [f"Website checked: {url}"]
    if title:
        parts.append(f"Title: {title}")
    if clean_text:
        parts.append(f"\nCopied Information:\n{clean_text}")
    else:
        parts.append("\nPage par readable text nahi mila.")
    if links and any(w in (instruction or "").lower() for w in ("link", "download", "dwload", "pdf", "file")):
        top_links = "\n".join(f"- {lk['label']}: {lk['url']}" for lk in links[:6])
        parts.append(f"\nUseful Links:\n{top_links}")
    return "\n".join(parts)


def run_web_task(
    *,
    url: str,
    instruction: str,
    storage: UserProjectStorage,
    user_id: str,
    chat_id: str,
    credentials: tuple[str, str] | None = None,
    log_fn: Callable[[str], None] = print,
    use_playwright_fallback: bool = True,
) -> dict[str, Any]:
    """Fetch public info/downloads fast via HTTP, or use Playwright for JS, popups, user login & downloads."""
    wants_dl = _wants_file_download(instruction)

    # 1) Try ultra-fast zero-RAM HTTP probe first (unless credentials are being submitted interactively)
    if credentials is None:
        probe = fast_http_probe(url)
        if probe.get("ok") and probe.get("kind") == "binary":
            rec = _save_downloaded_attachment(
                storage,
                user_id,
                chat_id,
                str(probe["filename"]),
                bytes(probe["bytes"]),
            )
            doc_summary = ""
            if rec.get("kind") == "document":
                att_path = storage.resolve_attachment_path(user_id, chat_id, rec["name"])
                if att_path:
                    extracted = extract_document_text(att_path, max_chars=1200).get("text", "")
                    if extracted:
                        doc_summary = f"\n\nExtracted Preview:\n{extracted[:900]}"
            return {
                "status": "completed",
                "reply": f"File download karke ready kar di hai: {rec['name']}{doc_summary}",
                "attachments": [rec],
            }

        if probe.get("ok") and probe.get("kind") == "html":
            if probe.get("has_captcha"):
                return {
                    "status": "blocked_captcha",
                    "reply": (
                        f"Is website ({probe['url']}) par CAPTCHA / 'Verify you are human' gate laga hai, "
                        "jise automation se bypass karna allowed nahi hai. Kripya browser mein khud verify karein."
                    ),
                    "attachments": [],
                }
            if probe.get("has_password"):
                set_pending_web_task(
                    user_id,
                    chat_id,
                    PendingWebTask(user_id=user_id, chat_id=chat_id, url=str(probe["url"]), instruction=instruction),
                )
                return {
                    "status": "needs_login",
                    "reply": (
                        f"Is website ({probe['url']}) par login maang rahi hai.\n"
                        "Apna ID/Username aur Password is tarah bhejein:\n"
                        "`id: aapka_username pass: aapka_password`\n"
                        "(Password chat history ya GitHub par save nahi kiya jayega — sirf login ke liye use hoga.)"
                    ),
                    "attachments": [],
                }
            # Direct downloadable link match inside HTML if user explicitly asked to download from a page
            if wants_dl and probe.get("links"):
                for lk in probe["links"]:
                    href_low = lk["url"].lower()
                    if any(href_low.endswith(ext) for ext in (".pdf", ".zip", ".png", ".jpg", ".jpeg", ".csv", ".docx", ".txt")):
                        dl_probe = fast_http_probe(lk["url"])
                        if dl_probe.get("ok") and dl_probe.get("kind") == "binary":
                            rec = _save_downloaded_attachment(
                                storage, user_id, chat_id, str(dl_probe["filename"]), bytes(dl_probe["bytes"])
                            )
                            return {
                                "status": "completed",
                                "reply": f"Website ({probe['url']}) se '{rec['name']}' download karke le aaya hoon!",
                                "attachments": [rec],
                            }
            # If public page yielded substantial readable text cleanly, return immediately (<1s)
            if len(str(probe.get("text") or "")) >= 220:
                return {
                    "status": "completed",
                    "reply": _format_extracted_summary(
                        str(probe["url"]),
                        "",
                        str(probe["text"]),
                        list(probe.get("links") or []),
                        instruction,
                    ),
                    "attachments": [],
                }

    if not use_playwright_fallback:
        return {
            "status": "error",
            "reply": f"Website ({url}) abhi load nahi ho payi.",
            "attachments": [],
        }

    # 2) Interactive Playwright Chromium path (JS-rendered pages, cookie popups, user-provided login, downloads)
    return _run_playwright_interactive(
        url=url,
        instruction=instruction,
        storage=storage,
        user_id=user_id,
        chat_id=chat_id,
        credentials=credentials,
        log_fn=log_fn,
    )


def _dismiss_web_popups(page) -> bool:
    try:
        return bool(
            page.evaluate(
                """() => {
                    const labels = [
                        'accept all', 'accept cookies', 'accept', 'i agree', 'agree',
                        'allow all', 'allow', 'continue', 'got it', 'ok', 'okay',
                        'not now', 'skip', 'dismiss', 'no thanks', 'close'
                    ];
                    let clicked = false;
                    const els = Array.from(document.querySelectorAll('button, [role="button"], a'));
                    for (const el of els) {
                        if (el.offsetParent === null) continue;
                        const txt = (el.innerText || el.textContent || el.getAttribute('aria-label') || '').trim().toLowerCase();
                        if (txt && txt.length <= 28 && labels.some((l) => txt === l || txt.startsWith(l + ' '))) {
                            el.click();
                            clicked = true;
                            break;
                        }
                    }
                    return clicked;
                }"""
            )
        )
    except Exception:
        return False


def _run_playwright_interactive(
    *,
    url: str,
    instruction: str,
    storage: UserProjectStorage,
    user_id: str,
    chat_id: str,
    credentials: tuple[str, str] | None,
    log_fn: Callable[[str], None],
) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    attachments: list[dict[str, Any]] = []
    pw = None
    browser = None
    try:
        pw = sync_playwright().start()
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--no-zygote", "--disable-dev-shm-usage", "--disable-gpu", "--js-flags=--max-old-space-size=80"],
        )
        context = browser.new_context(viewport={"width": 900, "height": 720}, accept_downloads=True)
        page = context.new_page()
        log_fn(f"[WEB AGENT] Opening {url}...")
        page.goto(url, wait_until="domcontentloaded", timeout=25_000)
        page.wait_for_timeout(1200)
        _dismiss_web_popups(page)

        body_low = (page.content() or "").lower()
        if any(m in body_low for m in CAPTCHA_MARKERS):
            return {
                "status": "blocked_captcha",
                "reply": (
                    f"Website ({page.url}) par CAPTCHA / human verification gate aa gaya hai. "
                    "Security check bypass nahi kiya ja sakta — kripya browser mein khud verify karein."
                ),
                "attachments": [],
            }

        has_pwd = page.locator('input[type="password"]').count() > 0
        if has_pwd and credentials is None:
            set_pending_web_task(
                user_id,
                chat_id,
                PendingWebTask(user_id=user_id, chat_id=chat_id, url=page.url, instruction=instruction),
            )
            return {
                "status": "needs_login",
                "reply": (
                    f"Is website ({page.url}) par login maang rahi hai.\n"
                    "Apna ID/Username aur Password is tarah bhejein:\n"
                    "`id: aapka_username pass: aapka_password`\n"
                    "(Password chat history ya GitHub par save nahi hoga — sirf live form fill karne ke liye use hoga.)"
                ),
                "attachments": [],
            }

        if has_pwd and credentials is not None:
            uid_val, pwd_val = credentials
            set_pending_web_task(user_id, chat_id, None)
            user_sel = page.locator(
                'input[type="email"], input[name*="user" i], input[name*="email" i], input[name*="login" i], input[type="text"]'
            ).first
            pwd_sel = page.locator('input[type="password"]').first
            if user_sel.count() > 0:
                user_sel.fill(uid_val)
            pwd_sel.fill(pwd_val)

            submit_btn = page.locator('button[type="submit"], input[type="submit"], button:has-text("Log in"), button:has-text("Sign in"), button:has-text("Login")').first
            if submit_btn.count() > 0:
                submit_btn.click()
            else:
                pwd_sel.press("Enter")
            page.wait_for_timeout(2500)
            _dismiss_web_popups(page)

            post_low = (page.content() or "").lower()
            if any(m in post_low for m in CAPTCHA_MARKERS):
                return {
                    "status": "blocked_captcha",
                    "reply": f"Login ke baad CAPTCHA / bot verification aaya hai ({page.url}). Kripya browser mein khud complete karein.",
                    "attachments": [],
                }
            if any(m in post_low for m in OTP_2FA_MARKERS):
                return {
                    "status": "needs_2fa",
                    "reply": f"Is account par OTP / 2-step verification maanga ja raha hai ({page.url}).",
                    "attachments": [],
                }
            if page.locator('input[type="password"]').count() > 0:
                return {
                    "status": "login_failed",
                    "reply": f"Login complete nahi ho paya ({page.url}) — kripya sahi ID/Password dubara check karke bhejein.",
                    "attachments": [],
                }

        # Try explicit download trigger if requested
        if _wants_file_download(instruction):
            dl_loc = page.locator('a[download], button:has-text("Download"), a:has-text("Download"), a[href$=".pdf"], a[href$=".zip"]').first
            if dl_loc.count() > 0:
                try:
                    with page.expect_download(timeout=12_000) as dl_info:
                        dl_loc.click()
                    dl = dl_info.value
                    tmp_path = Path(dl.path())
                    if tmp_path.is_file():
                        rec = _save_downloaded_attachment(storage, user_id, chat_id, dl.suggested_filename or tmp_path.name, tmp_path.read_bytes())
                        attachments.append(rec)
                except Exception:
                    pass

        page_title = ""
        try:
            page_title = (page.title() or "").strip()
        except Exception:
            pass
        extracted_text = ""
        links: list[dict[str, str]] = []
        try:
            data = page.evaluate(
                """() => ({
                    text: (document.body ? (document.body.innerText || '') : '').slice(0, 3500),
                    links: Array.from(document.querySelectorAll('a[href]')).slice(0, 20).map(a => ({
                        label: (a.innerText || '').trim().slice(0, 70),
                        url: a.href
                    })).filter(x => x.label && x.url.startsWith('http'))
                })"""
            )
            extracted_text = str(data.get("text") or "")
            links = list(data.get("links") or [])
        except Exception:
            pass

        summary = _format_extracted_summary(page.url, page_title, extracted_text, links, instruction)
        if attachments:
            names = ", ".join(a["name"] for a in attachments)
            summary = f"Downloaded: {names}\n\n{summary}"
        return {"status": "completed", "reply": summary, "attachments": attachments}
    except Exception as exc:
        return {"status": "error", "reply": f"Website open/read karte waqt error aaya: {exc}", "attachments": attachments}
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass
        gc.collect()
