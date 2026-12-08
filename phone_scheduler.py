"""Scheduled phone task & incoming-call auto-reply parser + per-user JSON persistence."""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from phone_agent import plan_local_phone_actions
from storage import UserProjectStorage, now_iso, sanitize_id

_SCHED_LOCK = threading.Lock()
MAX_KEEP_HISTORY = 40

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def _extract_clock_time(low: str) -> tuple[int, int] | None:
    """Parse '10:30 am', '9 pm', '14:15', 'subah 8 baje', 'raat 10 baje' -> (hour_24, minute)."""
    # 1) Explicit HH:MM am/pm or HH am/pm
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", low)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        ampm = m.group(3)
        if 1 <= hh <= 12 and 0 <= mm <= 59:
            if ampm == "pm" and hh != 12:
                hh += 12
            elif ampm == "am" and hh == 12:
                hh = 0
            return hh, mm

    # 2) Explicit 24h HH:MM
    m24 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", low)
    if m24:
        return int(m24.group(1)), int(m24.group(2))

    # 3) Hindi "<period> <N> baje" or "<N> baje"
    mb = re.search(r"(?:(subah|morning|dopahar|afternoon|shaam|sham|evening|raat|night)\s+)?(\d{1,2})(?::(\d{2}))?\s*(?:baje|bj|o'?clock)\b", low)
    if mb:
        period = (mb.group(1) or "").lower()
        hh = int(mb.group(2))
        mm = int(mb.group(3) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            if period in ("shaam", "sham", "evening", "raat", "night", "dopahar", "afternoon") and 1 <= hh < 12:
                hh += 12
            elif not period:
                if "shaam" in low or "sham" in low or "raat" in low or "night" in low or "evening" in low:
                    if 1 <= hh < 12:
                        hh += 12
            return hh, mm
    return None


def _extract_call_script(raw: str) -> str:
    """Extract what Methyl should say during the call ('bolna ...', 'kahna ...', 'say ...')."""
    patterns = [
        r"(?:aur|or|and)?\s*(?:unhe|unko|use|usko)?\s*(?:bolna|bol dena|kehna|kahna|bol|bata dena|say|tell)\s*(?:ki|ke|that)?\s*[:\-]?\s*[\"']?([^\"'\n]{3,220})[\"']?$",
        r"call\s+par\s+(?:yeh|ye)?\s*(?:bolna|kehna|jawab dena)\s*(?:ki|that)?\s*[:\-]?\s*(.+)$",
    ]
    for pat in patterns:
        m = re.search(pat, raw.strip(), flags=re.IGNORECASE)
        if m:
            txt = m.group(1).strip(" .\"'")
            if txt:
                return txt[:220]
    return ""


def parse_schedule_from_command(
    command: str,
    *,
    now_dt: datetime | None = None,
    tz_offset_minutes: int = 330,
) -> dict[str, Any] | None:
    """Detect scheduled device actions or incoming-call auto-answer rules from natural chat/voice."""
    raw = (command or "").strip()
    if not raw:
        return None
    low = raw.lower()
    user_tz = timezone(timedelta(minutes=int(tz_offset_minutes)))
    ref = now_dt if now_dt is not None else datetime.now(user_tz)

    # A) Incoming call auto-answer / unavailable rule
    if any(
        k in low
        for k in (
            "call aaye",
            "call aye",
            "phone aaye",
            "incoming call",
            "call utha lena",
            "auto answer",
            "auto pick",
            "call pickup",
        )
    ) and any(
        v in low
        for v in ("utha", "pick", "answer", "receive", "bolna", "jawab", "busy", "available", "nahi hou", "nhi hou", "on karo", "off karo", "band")
    ):
        disable = any(w in low for w in ("off karo", "band karo", "disable", "mat utha", "stop auto"))
        delay_m = re.search(r"(\d+)\s*(?:sec|second|seconds|s)\b", low)
        delay_sec = max(2, min(25, int(delay_m.group(1)))) if delay_m else 5
        reply_script = _extract_call_script(raw) or (
            "Namaste, main Akash ka AI assistant Methyl bol raha hoon. Woh abhi available nahi hain, kripya baad mein call karein ya message chhod dein."
        )
        return {
            "kind": "call_rule",
            "rule": {
                "enabled": not disable,
                "delay_sec": delay_sec,
                "reply_script": reply_script,
                "updated_at": now_iso(),
            },
            "speak": (
                "Incoming call auto-answer band kar diya hai."
                if disable
                else f"Incoming call auto-answer ON kar diya hai ({delay_sec}s wait ke baad pickup + GitHub/local sync): '{reply_script}'"
            ),
        }

    # B) Scheduled timed task detection
    has_future_marker = False
    trigger_dt: datetime | None = None

    # 1. Relative offset ("10 minute baad", "in 5 min", "2 ghante bad")
    rel_m = re.search(
        r"\b(?:in\s+)?(\d+)\s*(second|seconds|sec|minute|minutes|min|mint|hour|hours|hr|hrs|ghanta|ghante)\b(?:\s*(?:baad|bad|later|me|mein))?",
        low,
    )
    if rel_m and ("baad" in low or "bad" in low or "later" in low or low.startswith("in ") or "schedule" in low or "sdul" in low):
        val = max(1, int(rel_m.group(1)))
        unit = rel_m.group(2)
        if unit.startswith(("sec",)):
            trigger_dt = ref + timedelta(seconds=val)
        elif unit.startswith(("hour", "hr", "ghant")):
            trigger_dt = ref + timedelta(hours=val)
        else:
            trigger_dt = ref + timedelta(minutes=val)
        has_future_marker = True

    # 2. Explicit YYYY-MM-DD
    if trigger_dt is None:
        iso_m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", low)
        if iso_m:
            try:
                y, mo, d = int(iso_m.group(1)), int(iso_m.group(2)), int(iso_m.group(3))
                hh, mm = _extract_clock_time(low) or (9, 0)
                trigger_dt = datetime(y, mo, d, hh, mm, tzinfo=ref.tzinfo)
                has_future_marker = True
            except ValueError:
                trigger_dt = None

    # 3. Explicit "15 Dec" / "15 December" or "25 tarikh"
    if trigger_dt is None:
        dm = re.search(r"\b(\d{1,2})\s*(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", low)
        if dm:
            day = int(dm.group(1))
            month = MONTH_MAP[dm.group(2)]
            hh, mm = _extract_clock_time(low) or (9, 0)
            try:
                cand = datetime(ref.year, month, day, hh, mm, tzinfo=ref.tzinfo)
                if cand < ref - timedelta(minutes=2):
                    cand = datetime(ref.year + 1, month, day, hh, mm, tzinfo=ref.tzinfo)
                trigger_dt = cand
                has_future_marker = True
            except ValueError:
                trigger_dt = None
        else:
            tm = re.search(r"\b(\d{1,2})\s*(?:tarikh|tareekh|terik|tarik|date)\b", low)
            if tm:
                day = int(tm.group(1))
                hh, mm = _extract_clock_time(low) or (9, 0)
                try:
                    cand = datetime(ref.year, ref.month, day, hh, mm, tzinfo=ref.tzinfo)
                    if cand < ref:
                        next_m = ref.month + 1
                        next_y = ref.year + (1 if next_m > 12 else 0)
                        next_m = 1 if next_m > 12 else next_m
                        cand = datetime(next_y, next_m, day, hh, mm, tzinfo=ref.tzinfo)
                    trigger_dt = cand
                    has_future_marker = True
                except ValueError:
                    trigger_dt = None

    # 4. "kal" / "tomorrow" / "parso" / "aaj" / explicit schedule keyword + clock time
    if trigger_dt is None:
        clock = _extract_clock_time(low)
        is_tomorrow = bool(re.search(r"\b(kal|tomorrow)\b", low))
        is_parso = bool(re.search(r"\b(parso|day after tomorrow)\b", low))
        is_today = bool(re.search(r"\b(aaj|today)\b", low))
        has_sched_word = bool(re.search(r"\b(schedule|sdul|alarm|remind|baje)\b", low))
        if is_tomorrow or is_parso or (clock is not None and (is_today or has_sched_word)):
            hh, mm = clock or (9, 0)
            days_add = 2 if is_parso else (1 if is_tomorrow else 0)
            base_date = (ref + timedelta(days=days_add)).date()
            cand = datetime(base_date.year, base_date.month, base_date.day, hh, mm, tzinfo=ref.tzinfo)
            if days_add == 0 and cand <= ref:
                cand = cand + timedelta(days=1)
            trigger_dt = cand
            has_future_marker = True

    if not has_future_marker or trigger_dt is None:
        return None

    # Strip schedule/time words cleanly to parse the underlying device action (call, whatsapp, open_app, torch, etc.)
    call_script = _extract_call_script(raw)
    action_cmd = raw
    if call_script:
        # Remove trailing spoken script clause so action parser focuses on call/whatsapp target
        action_cmd = re.sub(
            r"(?:aur|or|and)?\s*(?:unhe|unko|use|usko)?\s*(?:bolna|bol dena|kehna|kahna|bol|bata dena|say|tell)\s*[\s\S]*$",
            "",
            action_cmd,
            flags=re.IGNORECASE,
        ).strip()
    action_cmd = re.sub(
        r"\b(kal|aaj|parso|tomorrow|today|subah|dopahar|shaam|sham|raat|morning|evening|night|schedule|sdul|karo|krna|karna|itni|tarikh|tareekh|terik|tarik|ko|baad|bad|mein|me|am|pm)\b",
        " ",
        action_cmd,
        flags=re.IGNORECASE,
    )
    action_cmd = re.sub(r"\b\d{1,2}(?::\d{2})?\s*(?:baje|bj|minute|minutes|min|hour|hours|ghanta|ghante|sec|seconds)?\b", " ", action_cmd, flags=re.IGNORECASE)
    action_cmd = re.sub(r"\s+", " ", action_cmd).strip(" ,.-")

    # Normalize verbs like "call lagani hai" -> "call lagao"
    action_cmd = re.sub(r"\bcall\s+(?:lagani|lgani|laga|karne|krni|karni)(?:\s+hai|\s+he)?\b", "call lagao", action_cmd, flags=re.IGNORECASE)

    planned = plan_local_phone_actions(action_cmd) or plan_local_phone_actions(raw)
    actions = list((planned or {}).get("actions") or [])
    if call_script:
        for act in actions:
            if act.get("type") in ("call_contact", "call_number"):
                act["call_script"] = call_script

    if not actions:
        actions = [{"type": "speak_only", "text": call_script or raw}]

    trigger_epoch_ms = int(trigger_dt.timestamp() * 1000)
    trigger_iso = trigger_dt.strftime("%Y-%m-%d %H:%M:%S")
    task_id = f"sch_{uuid.uuid4().hex[:8]}"
    speak_msg = call_script or (planned or {}).get("speak") or raw

    task = {
        "task_id": task_id,
        "command": raw,
        "action_command": action_cmd,
        "trigger_at_ms": trigger_epoch_ms,
        "trigger_iso": trigger_iso,
        "actions": actions,
        "speak_text": speak_msg,
        "call_script": call_script,
        "status": "pending",
        "executed_offline": False,
        "created_at": now_iso(),
    }
    return {
        "kind": "scheduled_task",
        "task": task,
        "speak": f"Schedule save kar diya ({trigger_iso}): {speak_msg} — GitHub aur local phone memory dono mein sync ho gaya hai (bina internet ke bhi chalega).",
    }


def _default_schedule_doc(user_id: str) -> dict[str, Any]:
    return {
        "user_id": sanitize_id(user_id, "default"),
        "updated_at": now_iso(),
        "call_rule": {
            "enabled": False,
            "delay_sec": 5,
            "reply_script": "Namaste, main Akash ka AI assistant Methyl bol raha hoon. Woh abhi available nahi hain, kripya message chhod dein.",
            "updated_at": now_iso(),
        },
        "tasks": [],
    }


def load_user_schedules(storage: UserProjectStorage, user_id: str) -> dict[str, Any]:
    uid = sanitize_id(user_id, "default")
    spath = storage.schedules_path(uid)
    with _SCHED_LOCK:
        if not spath.is_file():
            return _default_schedule_doc(uid)
        try:
            raw = json.loads(spath.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw.setdefault("tasks", [])
                raw.setdefault("call_rule", _default_schedule_doc(uid)["call_rule"])
                return raw
        except Exception:
            pass
        return _default_schedule_doc(uid)


def _save_schedule_doc(storage: UserProjectStorage, user_id: str, doc: dict[str, Any]) -> None:
    uid = sanitize_id(user_id, "default")
    spath = storage.schedules_path(uid)
    spath.parent.mkdir(parents=True, exist_ok=True)
    doc["updated_at"] = now_iso()
    # Keep all pending + recent 40 finished tasks
    tasks = list(doc.get("tasks") or [])
    pending = [t for t in tasks if t.get("status") == "pending"]
    finished = [t for t in tasks if t.get("status") != "pending"][-MAX_KEEP_HISTORY:]
    doc["tasks"] = pending + finished
    spath.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def save_scheduled_task(storage: UserProjectStorage, user_id: str, task: dict[str, Any]) -> dict[str, Any]:
    uid = sanitize_id(user_id, "default")
    with _SCHED_LOCK:
        doc = load_user_schedules_unlocked(storage, uid)
        doc["tasks"].append(task)
        _save_schedule_doc(storage, uid, doc)
        return task


def update_call_rule(storage: UserProjectStorage, user_id: str, rule: dict[str, Any]) -> dict[str, Any]:
    uid = sanitize_id(user_id, "default")
    with _SCHED_LOCK:
        doc = load_user_schedules_unlocked(storage, uid)
        doc["call_rule"] = rule
        _save_schedule_doc(storage, uid, doc)
        return rule


def mark_schedule_executed(
    storage: UserProjectStorage,
    user_id: str,
    task_id: str,
    *,
    ok: bool = True,
    detail: str = "",
    offline: bool = False,
) -> bool:
    uid = sanitize_id(user_id, "default")
    with _SCHED_LOCK:
        doc = load_user_schedules_unlocked(storage, uid)
        updated = False
        for t in doc.get("tasks", []):
            if t.get("task_id") == task_id:
                t["status"] = "executed" if ok else "failed"
                t["executed_offline"] = bool(offline)
                t["detail"] = detail[:200]
                t["executed_at"] = now_iso()
                updated = True
                break
        if updated:
            _save_schedule_doc(storage, uid, doc)
        return updated


def cancel_scheduled_task(storage: UserProjectStorage, user_id: str, task_id: str) -> bool:
    uid = sanitize_id(user_id, "default")
    with _SCHED_LOCK:
        doc = load_user_schedules_unlocked(storage, uid)
        before = len(doc.get("tasks", []))
        doc["tasks"] = [t for t in doc.get("tasks", []) if t.get("task_id") != task_id]
        if len(doc["tasks"]) != before:
            _save_schedule_doc(storage, uid, doc)
            return True
        return False


def load_user_schedules_unlocked(storage: UserProjectStorage, uid: str) -> dict[str, Any]:
    spath = storage.schedules_path(uid)
    if not spath.is_file():
        return _default_schedule_doc(uid)
    try:
        raw = json.loads(spath.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("tasks", [])
            raw.setdefault("call_rule", _default_schedule_doc(uid)["call_rule"])
            return raw
    except Exception:
        pass
    return _default_schedule_doc(uid)
