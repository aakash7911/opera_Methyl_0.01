"""Phone voice-control planner, safety guard, and live device action queue for Methyl Android Companion."""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


COMMON_ANDROID_APPS: dict[str, str] = {
    "whatsapp": "com.whatsapp",
    "watsapp": "com.whatsapp",
    "youtube": "com.google.android.youtube",
    "yt": "com.google.android.youtube",
    "instagram": "com.instagram.android",
    "insta": "com.instagram.android",
    "chrome": "com.android.chrome",
    "browser": "com.android.chrome",
    "camera": "com.android.camera",
    "settings": "com.android.settings",
    "setting": "com.android.settings",
    "phone": "com.google.android.dialer",
    "dialer": "com.google.android.dialer",
    "messages": "com.google.android.apps.messaging",
    "sms": "com.google.android.apps.messaging",
    "gmail": "com.google.android.gm",
    "maps": "com.google.android.apps.maps",
    "google maps": "com.google.android.apps.maps",
    "spotify": "com.spotify.music",
    "telegram": "org.telegram.messenger",
    "calculator": "com.google.android.calculator",
    "clock": "com.google.android.deskclock",
    "alarm": "com.google.android.deskclock",
    "play store": "com.android.vending",
    "playstore": "com.android.vending",
    "gallery": "com.google.android.apps.photos",
    "photos": "com.google.android.apps.photos",
    "files": "com.google.android.documentsui",
    "zomato": "com.application.zomato",
    "swiggy": "in.swiggy.android",
    "flipkart": "com.flipkart.android",
    "amazon": "in.amazon.mShop.android.shopping",
    "uber": "com.ubercab",
}

SENSITIVE_COMMAND_KEYWORDS = (
    "upi",
    "pay ",
    "payment",
    "paise bhejo",
    "money transfer",
    "bank",
    "pin ",
    "otp",
    "password",
    "delete all",
    "uninstall",
    "factory reset",
    "format phone",
)


def _needs_confirmation(command: str) -> bool:
    low = f" {(command or '').lower()} "
    return any(kw in low for kw in SENSITIVE_COMMAND_KEYWORDS)


def _extract_digits(text: str) -> str:
    digits = re.sub(r"[^0-9+]", "", text or "")
    return digits if len(re.sub(r"\D", "", digits)) >= 7 else ""


def plan_local_phone_actions(command: str, screen_context: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Fast deterministic parser (<2ms) for common Hinglish/English voice phone commands."""
    raw = (command or "").strip()
    if not raw:
        return None
    low = raw.lower().strip()
    requires_confirm = _needs_confirmation(raw)

    # 1. System navigation & screenshot
    if re.search(r"\b(go back|back jao|piche jao|peeche jao|back karo)\b", low) or low == "back":
        return {"speak": "Back kar raha hoon.", "actions": [{"type": "system_nav", "target": "back"}], "requires_confirm": False, "source": "local"}
    if re.search(r"\b(home screen|home jao|go home|home par jao)\b", low) or low == "home":
        return {"speak": "Home screen par ja raha hoon.", "actions": [{"type": "system_nav", "target": "home"}], "requires_confirm": False, "source": "local"}
    if re.search(r"\b(recent apps|recents|app switcher)\b", low):
        return {"speak": "Recent apps khol raha hoon.", "actions": [{"type": "system_nav", "target": "recents"}], "requires_confirm": False, "source": "local"}
    if re.search(r"\b(notification|notifications)\b", low):
        return {"speak": "Notifications khol raha hoon.", "actions": [{"type": "system_nav", "target": "notifications"}], "requires_confirm": False, "source": "local"}
    if re.search(r"\b(screenshot|screen shot)\b", low):
        return {"speak": "Screenshot le raha hoon.", "actions": [{"type": "system_nav", "target": "screenshot"}], "requires_confirm": False, "source": "local"}

    # 2. Scrolling
    if re.search(r"\b(scroll down|niche scroll|neeche scroll|niche jao|neeche karo|page down)\b", low):
        return {"speak": "Neeche scroll kar raha hoon.", "actions": [{"type": "scroll", "direction": "down"}], "requires_confirm": False, "source": "local"}
    if re.search(r"\b(scroll up|upar scroll|oopar scroll|upar jao|page up)\b", low):
        return {"speak": "Upar scroll kar raha hoon.", "actions": [{"type": "scroll", "direction": "up"}], "requires_confirm": False, "source": "local"}

    # 3. Hardware & system settings (torch, volume, wifi, bluetooth, dnd, brightness)
    if any(w in low for w in ("torch", "flashlight", "flash light")):
        turn_off = any(w in low for w in ("off", "band", "bnd", "close", "disable"))
        state = "off" if turn_off else "on"
        return {
            "speak": f"Flashlight {state} kar raha hoon.",
            "actions": [{"type": "device_setting", "setting": "flashlight", "value": state}],
            "requires_confirm": False,
            "source": "local",
        }
    if "volume" in low or "awaz" in low or "awaaz" in low or "mute" in low:
        if any(w in low for w in ("mute", "silent", "band", "chup")):
            return {"speak": "Phone mute kar raha hoon.", "actions": [{"type": "device_setting", "setting": "volume", "value": "mute"}], "requires_confirm": False, "source": "local"}
        if any(w in low for w in ("up", "badha", "zyada", "jyada", "high", "tez", "increase")):
            return {"speak": "Volume badha raha hoon.", "actions": [{"type": "device_setting", "setting": "volume", "value": "up"}], "requires_confirm": False, "source": "local"}
        if any(w in low for w in ("down", "kam", "low", "ghata", "dhire", "decrease")):
            return {"speak": "Volume kam kar raha hoon.", "actions": [{"type": "device_setting", "setting": "volume", "value": "down"}], "requires_confirm": False, "source": "local"}
    if "wifi" in low or "wi-fi" in low:
        return {"speak": "Wi-Fi settings khol raha hoon.", "actions": [{"type": "device_setting", "setting": "wifi", "value": "panel"}], "requires_confirm": False, "source": "local"}
    if "bluetooth" in low:
        return {"speak": "Bluetooth settings khol raha hoon.", "actions": [{"type": "device_setting", "setting": "bluetooth", "value": "panel"}], "requires_confirm": False, "source": "local"}

    # 4. Timer & Alarm
    tm = re.search(r"(\d+)\s*(minute|minutes|min|mint|second|seconds|sec|hour|hours|ghanta)\b.*?\b(timer|alarm)\b|\b(timer|alarm)\b.*?(\d+)\s*(minute|minutes|min|mint|second|seconds|sec)", low)
    if tm:
        num = int(tm.group(1) or tm.group(5) or 5)
        unit = (tm.group(2) or tm.group(6) or "minute").lower()
        secs = num * 3600 if unit.startswith(("hour", "ghanta")) else (num * 60 if unit.startswith("min") else num)
        return {
            "speak": f"{num} {unit} ka timer set kar raha hoon.",
            "actions": [{"type": "set_timer", "seconds": max(1, secs), "label": "Methyl Timer"}],
            "requires_confirm": False,
            "source": "local",
        }

    # 5. Direct tap / click on visible element ("click <label>" / "<label> par click karo")
    tap_m = (
        re.match(r"^(?:tap|click|daba|press)\s+(?:on\s+)?(.+)$", low)
        or re.match(r"^(.+?)\s+(?:par|pe)\s+(?:tap|click|click karo|tap karo)$", low)
        or re.search(r"\b(?:click|tap)\s+([a-z0-9 _.-]{2,30})$", low)
    )
    if tap_m and not any(app in low for app in COMMON_ANDROID_APPS):
        target_label = tap_m.group(1).strip(" .?!\"'")
        if target_label:
            return {
                "speak": f"'{target_label}' par tap kar raha hoon.",
                "actions": [{"type": "tap_text", "text": target_label}],
                "requires_confirm": requires_confirm,
                "source": "local",
            }

    # 6. Direct typing ("type <text>" / "likho <text>")
    type_m = re.match(r"^(?:type|likho|write|likh do)\s+(.+)$", raw, flags=re.IGNORECASE)
    if type_m:
        txt = type_m.group(1).strip()
        if txt:
            return {
                "speak": "Screen par type kar raha hoon.",
                "actions": [{"type": "type_text", "text": txt, "submit": False}],
                "requires_confirm": requires_confirm,
                "source": "local",
            }

    # 7. WhatsApp / SMS message
    wa_m = re.search(
        r"(?:whatsapp|watsapp|wa)\s+(?:par|pe|me|mein|to)?\s*(.+?)\s+(?:ko|to)\s+(?:msg|message|bolo|likho|bhejo|send)\s*[:\-]?\s*(.+)$",
        raw,
        flags=re.IGNORECASE,
    ) or re.search(
        r"(.+?)\s+ko\s+whatsapp\s+(?:par|pe)?\s*(?:message|msg)?\s*(?:bhejo|karo|likho)\s*[:\-]?\s*(.+)$",
        raw,
        flags=re.IGNORECASE,
    )
    if wa_m:
        recipient = wa_m.group(1).strip()
        message = wa_m.group(2).strip()
        digits = _extract_digits(recipient)
        return {
            "speak": f"{recipient} ko WhatsApp message taiyar kar raha hoon.",
            "actions": [
                {
                    "type": "send_whatsapp",
                    "recipient": recipient,
                    "phone": digits,
                    "message": message,
                }
            ],
            "requires_confirm": True if requires_confirm else False,
            "source": "local",
        }

    # 8. Phone call
    if any(w in low for w in ("call ", "call karo", "call lagao", "phone lagao", "dial ")):
        digits = _extract_digits(raw)
        target_name = re.sub(r"\b(ko|par|pe|please|zara|ek|bar|call|karo|lagao|phone|dial|kar|do)\b", " ", raw, flags=re.IGNORECASE)
        target_name = re.sub(r"\s+", " ", target_name).strip(" .?!-")
        if digits:
            return {
                "speak": f"{digits} par call laga raha hoon.",
                "actions": [{"type": "call_number", "phone": digits}],
                "requires_confirm": requires_confirm,
                "source": "local",
            }
        if target_name:
            return {
                "speak": f"{target_name} ko call karne ke liye dialer khol raha hoon.",
                "actions": [{"type": "call_contact", "name": target_name}],
                "requires_confirm": requires_confirm,
                "source": "local",
            }

    # 9. YouTube / Spotify play or search
    play_m = re.search(r"(?:youtube|yt)\s+(?:par|pe|me|mein)?\s*(.+?)\s*(?:chalao|play|bajao|search|dikhao|kholo)$", raw, flags=re.IGNORECASE)
    if play_m or ("youtube" in low and any(w in low for w in ("play", "chalao", "bajao", "search"))):
        query = play_m.group(1).strip() if play_m else re.sub(r"\b(youtube|yt|par|pe|play|chalao|bajao|search|karo|song|video)\b", " ", raw, flags=re.IGNORECASE).strip()
        if query:
            return {
                "speak": f"YouTube par '{query}' chala raha hoon.",
                "actions": [{"type": "play_media", "platform": "youtube", "query": query}],
                "requires_confirm": False,
                "source": "local",
            }

    # 10. Google / Web search
    search_m = re.search(r"(?:google\s+(?:par|pe)?\s*)?(?:search|khojo|dhundho|dhoondho)\s+(?:karo\s+)?(.+)$", raw, flags=re.IGNORECASE)
    if search_m:
        q = search_m.group(1).strip()
        if q:
            return {
                "speak": f"Google par '{q}' search kar raha hoon.",
                "actions": [{"type": "search_web", "query": q, "url": f"https://www.google.com/search?q={urllib.parse.quote(q)}"}],
                "requires_confirm": False,
                "source": "local",
            }

    # 11. Open known or named Android app
    for app_key, pkg in COMMON_ANDROID_APPS.items():
        if re.search(rf"\b{re.escape(app_key)}\b", low) and any(
            v in low for v in ("open", "kholo", "khol", "chalu", "start", "launch", "on karo")
        ):
            return {
                "speak": f"{app_key.title()} khol raha hoon.",
                "actions": [{"type": "open_app", "app_name": app_key.title(), "package": pkg}],
                "requires_confirm": False,
                "source": "local",
            }
    open_m = re.match(r"^(?:open|launch|start)\s+([a-zA-Z0-9 ._-]{2,32})$", low) or re.match(r"^([a-zA-Z0-9 ._-]{2,32})\s+(?:kholo|chalu karo|open karo)$", low)
    if open_m:
        app_label = open_m.group(1).strip()
        pkg = COMMON_ANDROID_APPS.get(app_label.lower(), "")
        return {
            "speak": f"{app_label} khol raha hoon.",
            "actions": [{"type": "open_app", "app_name": app_label, "package": pkg}],
            "requires_confirm": requires_confirm,
            "source": "local",
        }

    # 12. Match clickable label directly present on current phone screen snapshot
    if isinstance(screen_context, dict):
        nodes = screen_context.get("clickable_texts") or screen_context.get("nodes") or []
        for item in nodes:
            label = str(item.get("text") if isinstance(item, dict) else item or "").strip()
            if label and len(label) >= 2 and label.lower() in low:
                return {
                    "speak": f"Screen par '{label}' tap kar raha hoon.",
                    "actions": [{"type": "tap_text", "text": label}],
                    "requires_confirm": requires_confirm,
                    "source": "screen_match",
                }

    return None


def build_phone_control_prompt(command: str, screen_context: dict[str, Any] | None = None) -> str:
    """Compact LLM prompt (<1400 chars) turning spoken command + screen UI into JSON phone actions."""
    sc = screen_context if isinstance(screen_context, dict) else {}
    active_pkg = str(sc.get("package") or sc.get("active_app") or "unknown")[:80]
    clickable = [str(x)[:40] for x in (sc.get("clickable_texts") or [])[:18] if str(x).strip()]
    texts = [str(x)[:60] for x in (sc.get("visible_texts") or [])[:10] if str(x).strip()]

    screen_summary = f"ActiveApp={active_pkg}"
    if clickable:
        screen_summary += f" | Clickable={json.dumps(clickable, ensure_ascii=False)}"
    if texts:
        screen_summary += f" | ScreenText={json.dumps(texts, ensure_ascii=False)}"
    if len(screen_summary) > 650:
        screen_summary = screen_summary[:650] + "..."

    return (
        "You are Methyl, an Android Phone Control Assistant founded by Akash Raj. "
        "Convert the user's voice command + current phone screen into STRICT JSON ONLY (no markdown, no explanation):\n"
        '{"speak":"short natural Hinglish voice reply (no **)","requires_confirm":false,"actions":[{"type":"open_app|tap_text|type_text|scroll|system_nav|device_setting|call_contact|send_whatsapp|play_media|search_web|speak_only", ...}]}\n'
        "Allowed action shapes: "
        '{"type":"open_app","app_name":"WhatsApp","package":"com.whatsapp"}, '
        '{"type":"tap_text","text":"Send"}, '
        '{"type":"type_text","text":"hello","submit":true}, '
        '{"type":"scroll","direction":"down|up"}, '
        '{"type":"system_nav","target":"back|home|recents|notifications|screenshot"}, '
        '{"type":"device_setting","setting":"flashlight|volume|wifi|bluetooth","value":"on|off|up|down|mute|panel"}, '
        '{"type":"call_contact","name":"Mom"}, '
        '{"type":"send_whatsapp","recipient":"Rahul","phone":"","message":"hi"}, '
        '{"type":"play_media","platform":"youtube","query":"song"}, '
        '{"type":"search_web","query":"weather"}.\n'
        f"PHONE SCREEN: {screen_summary}\n"
        f"USER VOICE COMMAND: {command.strip()[:400]}"
    )


def parse_llm_phone_plan(raw_reply: str, fallback_command: str = "") -> dict[str, Any]:
    """Parse structured JSON action plan returned by Methyl AI, with clean prose fallback."""
    text = (raw_reply or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.MULTILINE).strip()
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                actions = obj.get("actions") if isinstance(obj.get("actions"), list) else []
                valid_actions = [a for a in actions if isinstance(a, dict) and a.get("type")]
                speak = str(obj.get("speak") or "").replace("**", "").strip()
                if not speak:
                    speak = "Command taiyar hai." if valid_actions else cleaned[:220]
                return {
                    "speak": speak,
                    "actions": valid_actions[:8],
                    "requires_confirm": bool(obj.get("requires_confirm")) or _needs_confirmation(fallback_command),
                    "source": "ai",
                }
        except Exception:
            pass

    plain = cleaned.replace("**", "").strip() or "Samajh gaya, aap aur detail batayein."
    return {
        "speak": plain[:320],
        "actions": [],
        "requires_confirm": False,
        "source": "ai_chat",
    }


@dataclass
class PhoneDeviceState:
    user_id: str
    device_name: str = "Android Companion"
    active_app: str = ""
    last_seen: float = 0.0
    pending_actions: list[dict[str, Any]] = field(default_factory=list)
    last_result: dict[str, Any] = field(default_factory=dict)


class PhoneDeviceHub:
    """Thread-safe per-user queue bridging Methyl Web UI & Android Companion App."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices: dict[str, PhoneDeviceState] = {}
        self._seq: int = 0

    def enqueue_plan(self, user_id: str, command: str, plan: dict[str, Any]) -> str:
        with self._lock:
            self._seq += 1
            batch_id = f"act_{int(time.time())}_{self._seq}"
            st = self._devices.setdefault(user_id, PhoneDeviceState(user_id=user_id))
            st.pending_actions.append(
                {
                    "batch_id": batch_id,
                    "command": command,
                    "speak": plan.get("speak", ""),
                    "requires_confirm": bool(plan.get("requires_confirm", False)),
                    "actions": list(plan.get("actions") or []),
                    "created_at": time.time(),
                }
            )
            if len(st.pending_actions) > 20:
                st.pending_actions = st.pending_actions[-20:]
            return batch_id

    def poll_actions(self, user_id: str, *, device_name: str = "", active_app: str = "") -> list[dict[str, Any]]:
        with self._lock:
            st = self._devices.setdefault(user_id, PhoneDeviceState(user_id=user_id))
            st.last_seen = time.time()
            if device_name:
                st.device_name = device_name[:60]
            if active_app:
                st.active_app = active_app[:100]
            items = list(st.pending_actions)
            st.pending_actions.clear()
            return items

    def ack_result(self, user_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            st = self._devices.setdefault(user_id, PhoneDeviceState(user_id=user_id))
            st.last_seen = time.time()
            if result.get("active_app"):
                st.active_app = str(result["active_app"])[:100]
            st.last_result = dict(result)

    def status(self, user_id: str) -> dict[str, Any]:
        with self._lock:
            st = self._devices.get(user_id)
            if st is None:
                return {
                    "connected": False,
                    "device_name": "",
                    "active_app": "",
                    "pending_count": 0,
                    "last_seen": 0,
                    "last_result": {},
                }
            now = time.time()
            return {
                "connected": (now - st.last_seen) <= 25.0,
                "device_name": st.device_name,
                "active_app": st.active_app,
                "pending_count": len(st.pending_actions),
                "last_seen": st.last_seen,
                "last_result": dict(st.last_result),
            }
