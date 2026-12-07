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
from document_utils import classify_attachment, extract_document_text, guess_mime_type
from image_editor import inspect_image


USER_DATA_ROOT = BASE_DIR / "user_data"
_STORE_LOCK = threading.Lock()


def sanitize_id(value: str, fallback: str = "default") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (value or "").strip()).strip("_").lower()
    return slug[:48] or fallback


def sanitize_filename(filename: str, fallback: str = "file.bin") -> str:
    base = Path(filename or "").name.strip()
    stem = re.sub(r"[^a-zA-Z0-9_.-]+", "_", Path(base).stem).strip("._") or Path(fallback).stem
    ext = re.sub(r"[^a-zA-Z0-9.]+", "", Path(base).suffix.lower())[:12]
    return f"{stem[:64]}{ext}"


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

    def attachments_dir(self, user_id: str, chat_id: str) -> Path:
        return self.chat_dir(user_id, chat_id) / "attachments"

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
            "attachments": [],
        }
        with _STORE_LOCK:
            cdir = self.chat_dir(uid, cid)
            (cdir / "files").mkdir(parents=True, exist_ok=True)
            (cdir / "attachments").mkdir(parents=True, exist_ok=True)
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
        attachments: list[dict] | None = None,
    ) -> dict:
        with _STORE_LOCK:
            meta_path = self.chat_meta_path(user_id, chat_id)
            if meta_path.is_file():
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            else:
                uid = sanitize_id(user_id, "default")
                cid = sanitize_id(chat_id, "chat")
                (self.chat_dir(uid, cid) / "files").mkdir(parents=True, exist_ok=True)
                (self.chat_dir(uid, cid) / "attachments").mkdir(parents=True, exist_ok=True)
                data = {
                    "chat_id": cid,
                    "user_id": uid,
                    "title": "New Chat",
                    "created_at": now_iso(),
                    "updated_at": now_iso(),
                    "messages": [],
                    "file_summaries": {},
                    "attachments": [],
                }

            ts = now_iso()
            msg_entry: dict = {
                "role": role,
                "content": content,
                "timestamp": ts,
                "files": files or [],
            }
            if attachments:
                msg_entry["attachments"] = attachments
            data["messages"].append(msg_entry)
            if role == "user" and data.get("title") in ("New Chat", "Attachment Chat", "") and content.strip():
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

    def save_attachment(
        self,
        user_id: str,
        chat_id: str,
        filename: str,
        raw_bytes: bytes,
        source: str = "upload",
    ) -> dict:
        """Save an uploaded or generated attachment, extract metadata/text, and store in chat.json."""
        adir = self.attachments_dir(user_id, chat_id)
        adir.mkdir(parents=True, exist_ok=True)
        clean_name = sanitize_filename(filename)
        candidate = adir / clean_name
        idx = 2
        while candidate.exists():
            candidate = adir / f"{Path(clean_name).stem}_{idx}{Path(clean_name).suffix}"
            idx += 1
        candidate.write_bytes(raw_bytes)
        return self.register_attachment_file(user_id, chat_id, candidate, source=source)

    def register_attachment_file(
        self,
        user_id: str,
        chat_id: str,
        file_path: Path,
        source: str = "edited",
    ) -> dict:
        """Index an existing file inside `attachments_dir` into chat metadata."""
        kind = classify_attachment(file_path.name)
        mime = guess_mime_type(file_path.name)
        extracted_text = ""
        if kind == "image":
            info = inspect_image(file_path, include_ocr=(source == "upload"))
            summary = info["summary"]
            extracted_text = info.get("ocr_text", "")
        else:
            info = extract_document_text(file_path, max_chars=12000)
            summary = info["summary"]
            extracted_text = info.get("text", "")

        record = {
            "name": file_path.name,
            "kind": kind,
            "mime": mime,
            "size": file_path.stat().st_size if file_path.exists() else 0,
            "summary": summary,
            "extracted_text": extracted_text,
            "source": source,
            "uploaded_at": now_iso(),
        }

        with _STORE_LOCK:
            meta_path = self.chat_meta_path(user_id, chat_id)
            if meta_path.is_file():
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            else:
                uid = sanitize_id(user_id, "default")
                cid = sanitize_id(chat_id, "chat")
                (self.chat_dir(uid, cid) / "files").mkdir(parents=True, exist_ok=True)
                (self.chat_dir(uid, cid) / "attachments").mkdir(parents=True, exist_ok=True)
                data = {
                    "chat_id": cid,
                    "user_id": uid,
                    "title": "New Chat",
                    "created_at": now_iso(),
                    "updated_at": now_iso(),
                    "messages": [],
                    "file_summaries": {},
                    "attachments": [],
                }
            atts: list[dict] = [a for a in data.get("attachments", []) if a.get("name") != record["name"]]
            atts.append(record)
            data["attachments"] = atts
            data["updated_at"] = now_iso()
            meta_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return {k: v for k, v in record.items() if k != "extracted_text"}

    def list_attachments(self, user_id: str, chat_id: str, include_text: bool = False) -> list[dict]:
        chat = self.get_chat(user_id, chat_id) or {}
        atts = chat.get("attachments", [])
        if include_text:
            return list(atts)
        return [{k: v for k, v in a.items() if k != "extracted_text"} for a in atts]

    def resolve_attachment_path(self, user_id: str, chat_id: str, rel_name: str) -> Path | None:
        adir = self.attachments_dir(user_id, chat_id)
        if not adir.is_dir():
            return None
        target = resolve_safe_path(adir, Path(rel_name).name)
        return target if target.is_file() else None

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

    def _build_unlimited_memory_sections(
        self,
        messages: list[dict],
        new_user_message: str,
    ) -> tuple[list[str], list[str]]:
        """Build tiered long-term recall + recent 10-turn context so unlimited chats never lose details."""
        recent_window = 10
        recent = messages[-recent_window:]
        older = messages[:-recent_window]

        archive_lines: list[str] = []
        if older:
            query_words = {
                w for w in re.findall(r"[a-zA-Z0-9_]{3,}", (new_user_message or "").lower())
                if w not in {"kya", "hai", "hain", "kar", "karo", "krna", "mere", "saath", "sath", "mein", "the", "and", "for", "this", "that", "what"}
            }
            scored: list[tuple[int, int]] = []
            for idx, msg in enumerate(older):
                txt = (msg.get("content") or "").lower()
                score = sum(1 for w in query_words if w in txt)
                # Always boost earliest 2 turns so initial identity/goals stay pinned
                if idx < 2:
                    score += 3
                scored.append((score, idx))

            # Pick up to 6 highest-relevance / earliest turns in chronological order
            chosen_idxs = sorted(
                [idx for score, idx in sorted(scored, key=lambda x: (-x[0], x[1]))[:6] if score > 0 or idx < 2]
            )
            budget = 1400
            for idx in chosen_idxs:
                msg = older[idx]
                role_label = "U" if msg.get("role") == "user" else "A"
                ts = msg.get("timestamp", "")
                body = (msg.get("content") or "").strip().replace("\n", " ")
                if len(body) > 190:
                    body = body[:190] + "..."
                line = f"[{ts}] {role_label}: {body}"
                if budget - len(line) < 0:
                    break
                archive_lines.append(line)
                budget -= len(line) + 1

            # Compact milestone digest for remaining older turns if budget permits
            digest_parts: list[str] = []
            for idx, msg in enumerate(older):
                if idx in chosen_idxs or msg.get("role") != "user":
                    continue
                snippet = (msg.get("content") or "").strip().replace("\n", " ")[:60]
                if snippet:
                    digest_parts.append(f"[{msg.get('timestamp', '')}] {snippet}")
            if digest_parts and budget > 120:
                joined_digest = " | ".join(digest_parts[-12:])[:budget]
                archive_lines.append(f"Earlier topics ({len(older)} msgs): {joined_digest}")

        history_lines: list[str] = []
        for msg in recent:
            role_label = "U" if msg.get("role") == "user" else "A"
            ts = msg.get("timestamp", "")
            body = (msg.get("content") or "").strip()
            if len(body) > 300:
                body = body[:300] + " ..."
            att_names = [a.get("name") for a in (msg.get("attachments") or []) if a.get("name")]
            att_tag = f" [{','.join(att_names)}]" if att_names else ""
            history_lines.append(f"[{ts}] {role_label}{att_tag}: {body}")

        return archive_lines, history_lines

    def build_memory_prompt(
        self,
        user_id: str,
        chat_id: str,
        new_user_message: str,
        current_attachment_names: list[str] | None = None,
    ) -> str:
        """Construct a compact conversational, document, photo, and project memory prompt for Gemini."""
        chat = self.get_chat(user_id, chat_id) or {}
        messages: list[dict] = chat.get("messages", [])
        file_summaries: dict[str, str] = chat.get("file_summaries", {})
        all_attachments: list[dict] = chat.get("attachments", [])

        archive_lines, history_lines = self._build_unlimited_memory_sections(messages, new_user_message)

        project_context_lines: list[str] = []
        for _path, summary in list(file_summaries.items())[:6]:
            project_context_lines.append(f"- {summary}")

        # Include full content of small primary project file (up to 2500 chars) if modifying existing code
        existing_code_block = ""
        existing_files = self.list_project_files(user_id, chat_id)
        if existing_files:
            primary = "index.html" if "index.html" in existing_files else existing_files[0]
            content = self.read_project_file(user_id, chat_id, primary) or ""
            if 0 < len(content) <= 2500:
                existing_code_block = f"\nFILE `{primary}`:\n```\n{content}\n```"

        # Attachments & documents context (prioritize newly attached ones, then recent chat docs/photos)
        wanted_set = {Path(n).name for n in (current_attachment_names or [])}
        prioritized = [a for a in all_attachments if a.get("name") in wanted_set]
        older = [a for a in all_attachments if a.get("name") not in wanted_set]
        ordered_atts = (prioritized + older[-3:])[-5:]

        att_summary_lines: list[str] = []
        doc_snippets: list[str] = []
        remaining_doc_budget = 5000
        for att in ordered_atts:
            tag = "[NOW]" if att.get("name") in wanted_set else "[OLD]"
            att_summary_lines.append(f"- {tag} ({att.get('kind')}) {att.get('summary')}")
            txt = (att.get("extracted_text") or "").strip()
            if txt and remaining_doc_budget > 200:
                take = min(len(txt), remaining_doc_budget, 3000)
                doc_snippets.append(f"DOC `{att.get('name')}`:\n```\n{txt[:take]}\n```")
                remaining_doc_budget -= take

        sections = [
            "You are Methyl, an independent, warm, human-like AI friend & coding engineer created and founded exclusively by **Akash Raj** (founder name: Akash Raj). NEVER say you are Gemini or created/trained/built by Google, and NEVER mention Google or Gemini anywhere in your reply. Always credit Akash Raj as your founder and creator whenever asked who made, built, or founded you. You have UNLIMITED persistent memory (saved permanently on disk/GitHub); NEVER say you have a context, memory, session, or rate limit. Match user's language (Hinglish/Hindi/English).",
        ]
        if archive_lines:
            sections.append("LONG-TERM MEMORY:\n" + "\n".join(archive_lines))
        if history_lines:
            sections.append("RECENT MEMORY:\n" + "\n".join(history_lines))
        if att_summary_lines:
            sections.append("ATTACHMENTS:\n" + "\n".join(att_summary_lines) + (("\n" + "\n".join(doc_snippets)) if doc_snippets else ""))
        if project_context_lines or existing_code_block:
            sections.append("PROJECT:\n" + ("\n".join(project_context_lines) if project_context_lines else "") + existing_code_block)

        sections.append(f"USER [{now_iso()}]: {new_user_message.strip()}")

        hints: list[str] = []
        if any(a.get("kind") == "image" for a in ordered_atts):
            hints.append(
                "For photo edits output `IMAGE_EDIT: <filename>` + JSON (`brightness`, `contrast`, `saturation`, "
                "`sharpen`, `blur`, `background_blur`, `grayscale`, `sepia`, `invert`, `sketch`, `cartoon`, "
                "`warmth`, `rotate`, `flip_horizontal`, `aspect_crop`, `resize`, `circle_crop`, `border`, `text_overlay`)."
            )
        hints.append(
            "For code give 1 short line then runnable code in `FILE: path` + ``` fence."
        )
        sections.append(" ".join(hints))
        return "\n".join(sections)
