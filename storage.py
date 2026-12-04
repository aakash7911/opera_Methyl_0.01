"""Per-user persistent chat memory and single-project file storage."""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from code_utils import resolve_safe_path, summarize_code_file
from config import BASE_DIR


USER_DATA_ROOT = BASE_DIR / "user_data"
_STORE_LOCK = threading.Lock()


def sanitize_id(value: str, fallback: str = "default") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (value or "").strip()).strip("_").lower()
    return slug[:48] or fallback


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


class UserProjectStorage:
    """Stores each user's conversations (with timestamps) and unified project files."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or USER_DATA_ROOT

    def chat_dir(self, user_id: str, chat_id: str) -> Path:
        uid = sanitize_id(user_id, "default")
        cid = sanitize_id(chat_id, "chat")
        return self.root / uid / cid

    def files_dir(self, user_id: str, chat_id: str) -> Path:
        return self.chat_dir(user_id, chat_id) / "files"

    def chat_meta_path(self, user_id: str, chat_id: str) -> Path:
        return self.chat_dir(user_id, chat_id) / "chat.json"

    def create_chat(self, user_id: str, title: str = "New Chat", chat_id: str | None = None) -> dict:
        uid = sanitize_id(user_id, "default")
        cid = sanitize_id(chat_id or uuid.uuid4().hex[:10], "chat")
        ts = now_iso()
        data = {
            "chat_id": cid,
            "user_id": uid,
            "title": (title or "New Chat").strip()[:80],
            "created_at": ts,
            "updated_at": ts,
            "messages": [],
            "file_summaries": {},
        }
        with _STORE_LOCK:
            cdir = self.chat_dir(uid, cid)
            (cdir / "files").mkdir(parents=True, exist_ok=True)
            self.chat_meta_path(uid, cid).write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data

    def get_or_create_chat(self, user_id: str, chat_id: str | None, title: str = "New Chat") -> dict:
        if chat_id:
            existing = self.get_chat(user_id, chat_id)
            if existing is not None:
                return existing
        return self.create_chat(user_id, title=title, chat_id=chat_id)

    def get_chat(self, user_id: str, chat_id: str) -> dict | None:
        path = self.chat_meta_path(user_id, chat_id)
        if not path.is_file():
            return None
        with _STORE_LOCK:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return None

    def list_chats(self, user_id: str) -> list[dict]:
        uid = sanitize_id(user_id, "default")
        udir = self.root / uid
        if not udir.is_dir():
            return []
        items: list[dict] = []
        for meta in udir.glob("*/chat.json"):
            try:
                raw = json.loads(meta.read_text(encoding="utf-8"))
                items.append(
                    {
                        "chat_id": raw["chat_id"],
                        "title": raw.get("title", "New Chat"),
                        "updated_at": raw.get("updated_at", ""),
                        "message_count": len(raw.get("messages", [])),
                    }
                )
            except Exception:
                continue
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items

    def append_message(
        self,
        user_id: str,
        chat_id: str,
        role: str,
        content: str,
        files: list[str] | None = None,
    ) -> dict:
        with _STORE_LOCK:
            meta_path = self.chat_meta_path(user_id, chat_id)
            if meta_path.is_file():
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            else:
                uid = sanitize_id(user_id, "default")
                cid = sanitize_id(chat_id, "chat")
                (self.chat_dir(uid, cid) / "files").mkdir(parents=True, exist_ok=True)
                data = {
                    "chat_id": cid,
                    "user_id": uid,
                    "title": "New Chat",
                    "created_at": now_iso(),
                    "updated_at": now_iso(),
                    "messages": [],
                    "file_summaries": {},
                }

            ts = now_iso()
            data["messages"].append(
                {
                    "role": role,
                    "content": content,
                    "timestamp": ts,
                    "files": files or [],
                }
            )
            if role == "user" and data.get("title") in ("New Chat", "") and content.strip():
                data["title"] = content.strip().splitlines()[0][:52]
            data["updated_at"] = ts
            meta_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            return data

    def save_code_files(self, user_id: str, chat_id: str, parsed_files: list[tuple[str, str]]) -> list[str]:
        """Save or update code files inside this chat's single unified project directory."""
        fdir = self.files_dir(user_id, chat_id)
        fdir.mkdir(parents=True, exist_ok=True)
        saved_paths: list[str] = []

        with _STORE_LOCK:
            meta_path = self.chat_meta_path(user_id, chat_id)
            data = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {
                "chat_id": sanitize_id(chat_id, "chat"),
                "user_id": sanitize_id(user_id, "default"),
                "title": "New Chat",
                "created_at": now_iso(),
                "updated_at": now_iso(),
                "messages": [],
                "file_summaries": {},
            }
            summaries: dict[str, str] = data.setdefault("file_summaries", {})

            fdir_resolved = fdir.resolve()
            for rel_path, code in parsed_files:
                target = resolve_safe_path(fdir_resolved, rel_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(code, encoding="utf-8")
                norm_rel = str(target.relative_to(fdir_resolved))
                summaries[norm_rel] = summarize_code_file(norm_rel, code)
                saved_paths.append(norm_rel)

            data["updated_at"] = now_iso()
            meta_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return saved_paths

    def list_project_files(self, user_id: str, chat_id: str) -> list[str]:
        fdir = self.files_dir(user_id, chat_id)
        if not fdir.is_dir():
            return []
        return sorted(str(p.relative_to(fdir)) for p in fdir.rglob("*") if p.is_file())

    def read_project_file(self, user_id: str, chat_id: str, rel_path: str) -> str | None:
        fdir = self.files_dir(user_id, chat_id)
        target = resolve_safe_path(fdir, rel_path)
        if not target.is_file():
            return None
        return target.read_text(encoding="utf-8", errors="replace")

    def build_memory_prompt(self, user_id: str, chat_id: str, new_user_message: str) -> str:
        """Construct a compact conversational + project memory prompt for Gemini."""
        chat = self.get_chat(user_id, chat_id) or {}
        messages: list[dict] = chat.get("messages", [])
        file_summaries: dict[str, str] = chat.get("file_summaries", {})

        history_lines: list[str] = []
        # Include up to last 8 turns with timestamps so Methyl remembers what was said & when
        for msg in messages[-8:]:
            role_label = "User" if msg.get("role") == "user" else "Methyl"
            ts = msg.get("timestamp", "")
            body = (msg.get("content") or "").strip()
            if len(body) > 550:
                body = body[:550] + " ...[trimmed]"
            history_lines.append(f"[{ts}] {role_label}: {body}")

        project_context_lines: list[str] = []
        for path, summary in list(file_summaries.items())[:12]:
            project_context_lines.append(f"- {summary}")

        # Include full content of small primary project file (up to 3500 chars) if modifying existing code
        existing_code_block = ""
        existing_files = self.list_project_files(user_id, chat_id)
        if existing_files:
            primary = "index.html" if "index.html" in existing_files else existing_files[0]
            content = self.read_project_file(user_id, chat_id, primary) or ""
            if 0 < len(content) <= 3500:
                existing_code_block = f"\nCURRENT PROJECT FILE `{primary}`:\n```\n{content}\n```"

        history_block = "\n".join(history_lines) if history_lines else "(First message in this chat)"
        files_block = "\n".join(project_context_lines) if project_context_lines else "(No files saved in this project yet)"

        return (
            "You are Methyl, a warm, intelligent, human-like AI assistant and expert software engineer.\n"
            "You can talk naturally like a friendly human (matching the user's language: Hinglish, Hindi, or English) "
            "AND write clean, colorful, accurate, directly runnable code whenever asked.\n\n"
            f"CONVERSATION MEMORY (what was said & when):\n{history_block}\n\n"
            f"CURRENT PROJECT FILES (all code in this chat stays in one project):\n{files_block}"
            f"{existing_code_block}\n\n"
            f"NEW USER MESSAGE [{now_iso()}]:\n{new_user_message.strip()}\n\n"
            "INSTRUCTIONS:\n"
            "1. If the user is chatting, asking a question, or asking about earlier messages/topics/times, reply naturally and accurately from CONVERSATION MEMORY.\n"
            "2. If the user asks to create or update code, first give a brief 1-2 line friendly reply, then provide the complete updated code inside fenced code blocks prefixed by `FILE: relative/path.ext` (for HTML/UI, make it colorful, modern, vibrant, and self-contained in `FILE: index.html` unless separate files are needed).\n"
            "3. Never write `# TODO` or `# ... rest of code` placeholders."
        )
