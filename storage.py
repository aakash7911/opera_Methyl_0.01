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
from token_brain import (
    TokenBrain,
    append_sft_training_artifacts,
    classify_training_turn,
    tokenize_text,
)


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

    def __init__(self, root: Path | None = None, training_corpus_root: Path | None = None) -> None:
        self.root = root or USER_DATA_ROOT
        if training_corpus_root is not None:
            self.training_corpus_dir = training_corpus_root
        elif root is None:
            self.training_corpus_dir = BASE_DIR / "training_corpus"
        else:
            self.training_corpus_dir = self.root / "_training_corpus"

    def user_dir(self, user_id: str) -> Path:
        uid = sanitize_id(user_id, "default")
        return self.root / uid

    def training_dir(self, user_id: str) -> Path:
        return self.user_dir(user_id) / "training"

    def token_brain_path(self, user_id: str) -> Path:
        return self.user_dir(user_id) / "token_brain.json"

    def account_path(self, user_id: str) -> Path:
        return self.user_dir(user_id) / "account.json"

    def schedules_path(self, user_id: str) -> Path:
        return self.user_dir(user_id) / "schedules.json"

    def get_account(self, user_id: str) -> dict | None:
        acc_path = self.account_path(user_id)
        with _STORE_LOCK:
            if not acc_path.is_file():
                return None
            try:
                data = json.loads(acc_path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else None
            except Exception:
                return None

    def save_account(self, user_id: str, account_data: dict) -> dict:
        uid = sanitize_id(user_id, "default")
        acc_path = self.account_path(uid)
        with _STORE_LOCK:
            acc_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "user_id": uid,
                "recovery_key": str(account_data.get("recovery_key") or ""),
                "created_at": str(account_data.get("created_at") or now_iso()),
                "updated_at": now_iso(),
            }
            acc_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            return payload

    def learn_tokens(self, user_id: str, prompt_text: str, reply_text: str) -> dict:
        """Tokenize, cluster, export ChatML SFT shards + tokenizer vocab, and persist token_brain.json."""
        uid = sanitize_id(user_id, "default")
        tb_path = self.token_brain_path(uid)
        with _STORE_LOCK:
            brain = TokenBrain.load(tb_path)
            stats = brain.learn(prompt_text, reply_text)
            if stats.get("learned_prompt_tokens", 0) > 0:
                sample = brain.build_sft_sample(prompt_text, reply_text)
                if sample is not None:
                    append_sft_training_artifacts(
                        self.training_dir(uid),
                        sample,
                        brain,
                        anonymize=False,
                        user_id=uid,
                    )
                    append_sft_training_artifacts(
                        self.training_corpus_dir,
                        sample,
                        brain,
                        anonymize=True,
                    )
                brain.save(tb_path)
            return stats

    def get_training_manifest(self, user_id: str | None = None) -> dict:
        """Return AI training cluster manifest (per-user or global clustered corpus)."""
        base = self.training_dir(user_id) if user_id else self.training_corpus_dir
        manifest_path = base / "cluster_manifest.json"
        if not manifest_path.is_file():
            return {"schema": "methyl-sft-cluster-v2", "total_samples": 0, "total_clusters": 0, "clusters": {}}
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {"total_samples": 0, "clusters": {}}
        except Exception:
            return {"total_samples": 0, "clusters": {}}

    def recall_tokens(self, user_id: str, prompt_text: str) -> dict:
        """Recall matching word-level token links (user brain first, global corpus brain fallback)."""
        tb_path = self.token_brain_path(user_id)
        global_tb_path = self.training_corpus_dir / "global_token_brain.json"
        with _STORE_LOCK:
            res = {"matched_tokens": [], "cluster": "general_dialogue", "prompt_hint": "", "composed_reply": "", "confidence": 0.0}
            if tb_path.is_file():
                res = TokenBrain.load(tb_path).recall_and_compose(prompt_text)
            if float(res.get("confidence", 0.0)) < 0.35 and global_tb_path.is_file():
                g_res = TokenBrain.load(global_tb_path).recall_and_compose(prompt_text)
                if float(g_res.get("confidence", 0.0)) > float(res.get("confidence", 0.0)):
                    return g_res
            return res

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
        """Build compact tiered long-term recall + recent context so unlimited chats stay fast (<1800 chars)."""
        recent_window = 6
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
                if idx < 2:
                    score += 2
                scored.append((score, idx))

            chosen_idxs = sorted(
                [idx for score, idx in sorted(scored, key=lambda x: (-x[0], x[1]))[:4] if score > 0 or idx < 2]
            )
            budget = 450
            for idx in chosen_idxs:
                msg = older[idx]
                role_label = "U" if msg.get("role") == "user" else "A"
                ts = msg.get("timestamp", "")
                body = (msg.get("content") or "").strip().replace("\n", " ")
                if len(body) > 135:
                    body = body[:135] + "..."
                line = f"[{ts}] {role_label}: {body}"
                if budget - len(line) < 0:
                    break
                archive_lines.append(line)
                budget -= len(line) + 1

            digest_parts: list[str] = []
            for idx, msg in enumerate(older):
                if idx in chosen_idxs or msg.get("role") != "user":
                    continue
                snippet = (msg.get("content") or "").strip().replace("\n", " ")[:45]
                if snippet:
                    digest_parts.append(snippet)
            if digest_parts and budget > 80:
                archive_lines.append(f"Earlier ({len(older)}): " + " | ".join(digest_parts[-6:])[:budget])

        history_lines: list[str] = []
        hist_budget = 750
        for msg in recent:
            role_label = "U" if msg.get("role") == "user" else "A"
            ts = msg.get("timestamp", "")
            body = (msg.get("content") or "").strip().replace("\n", " ")
            if len(body) > 160:
                body = body[:160] + "..."
            att_names = [a.get("name") for a in (msg.get("attachments") or []) if a.get("name")]
            att_tag = f" [{','.join(att_names)}]" if att_names else ""
            line = f"[{ts}] {role_label}{att_tag}: {body}"
            if hist_budget - len(line) < 0 and len(history_lines) >= 2:
                continue
            history_lines.append(line)
            hist_budget -= len(line) + 1

        return archive_lines, history_lines

    def build_memory_prompt(
        self,
        user_id: str,
        chat_id: str,
        new_user_message: str,
        current_attachment_names: list[str] | None = None,
    ) -> str:
        """Construct a fast, compact conversational, document, photo, and project memory prompt."""
        chat = self.get_chat(user_id, chat_id) or {}
        messages: list[dict] = chat.get("messages", [])
        file_summaries: dict[str, str] = chat.get("file_summaries", {})
        all_attachments: list[dict] = chat.get("attachments", [])

        archive_lines, history_lines = self._build_unlimited_memory_sections(messages, new_user_message)

        project_context_lines: list[str] = []
        for _path, summary in list(file_summaries.items())[:4]:
            project_context_lines.append(f"- {summary[:120]}")

        # Include primary code snippet (up to 900 chars) so follow-up code edits work fast without bloating prompts
        existing_code_block = ""
        existing_files = self.list_project_files(user_id, chat_id)
        if existing_files:
            primary = "index.html" if "index.html" in existing_files else existing_files[0]
            content = self.read_project_file(user_id, chat_id, primary) or ""
            if 0 < len(content) <= 900:
                existing_code_block = f"\nFILE `{primary}`:\n```\n{content}\n```"
            elif len(content) > 900:
                existing_code_block = f"\nFILE `{primary}` (head):\n```\n{content[:700]}\n```"

        # Attachments & documents: only inject full excerpt for current turn or explicitly referenced docs
        wanted_set = {Path(n).name for n in (current_attachment_names or [])}
        msg_low = (new_user_message or "").lower()
        prioritized = [a for a in all_attachments if a.get("name") in wanted_set]
        older = [a for a in all_attachments if a.get("name") not in wanted_set]
        ordered_atts = (prioritized + older[-2:])[-3:]

        att_summary_lines: list[str] = []
        doc_snippets: list[str] = []
        remaining_doc_budget = 950
        for att in ordered_atts:
            is_now = att.get("name") in wanted_set
            tag = "[NOW]" if is_now else "[OLD]"
            att_summary_lines.append(f"- {tag} ({att.get('kind')}) {str(att.get('summary') or '')[:140]}")
            txt = (att.get("extracted_text") or "").strip()
            mentioned = str(att.get("name") or "").lower() in msg_low or any(
                k in msg_low for k in ("doc", "pdf", "file", "screenshot", "photo", "padh", "read")
            )
            if txt and remaining_doc_budget > 120 and (is_now or mentioned):
                take = min(len(txt), remaining_doc_budget, 900)
                doc_snippets.append(f"DOC `{att.get('name')}`:\n```\n{txt[:take]}\n```")
                remaining_doc_budget -= take

        sections = [
            "You are Methyl, founded by Akash Raj with UNLIMITED persistent memory. NEVER mention Google/Gemini or limits; credit Akash Raj when asked who made you. Read the user's mood carefully: if they are sad, stressed, or serious, be warm, empathetic, calm and supportive (never joke or laugh); if they are playful, joking, or chill, be genuinely witty and funny like a close friend without fake 'ahaha' laughs. Use emojis sparingly (0-2 max, only when natural). NEVER wrap words in ** asterisks (**bold**); write clean plain text with blank lines & simple bullets.",
        ]
        if archive_lines:
            sections.append("LONG-TERM MEMORY:\n" + "\n".join(archive_lines))
        if history_lines:
            sections.append("RECENT MEMORY:\n" + "\n".join(history_lines))
        cross_chat_lines: list[str] = []
        cross_budget = 420
        for other in self.list_chats(user_id):
            ocid = str(other.get("chat_id") or "")
            if not ocid or ocid == chat_id or other.get("message_count", 0) <= 0:
                continue
            odata = self.get_chat(user_id, ocid) or {}
            omsgs = odata.get("messages") or []
            if not omsgs:
                continue
            last_u = next((m.get("content", "") for m in reversed(omsgs) if m.get("role") == "user"), "")
            line = f"- [{other.get('title', 'Chat')[:36]}] {re.sub(r'\s+', ' ', str(last_u)).strip()[:100]}"
            if cross_budget - len(line) < 0:
                break
            cross_chat_lines.append(line)
            cross_budget -= len(line)
            if len(cross_chat_lines) >= 3:
                break
        if cross_chat_lines:
            sections.append("CROSS-CHAT HISTORY:\n" + "\n".join(cross_chat_lines))
        if att_summary_lines:
            sections.append("ATTACHMENTS:\n" + "\n".join(att_summary_lines) + (("\n" + "\n".join(doc_snippets)) if doc_snippets else ""))
        if project_context_lines or existing_code_block:
            sections.append("PROJECT:\n" + ("\n".join(project_context_lines) if project_context_lines else "") + existing_code_block)

        token_recall = self.recall_tokens(user_id, new_user_message)
        token_hint = str(token_recall.get("prompt_hint") or "").strip()
        if token_hint:
            sections.append(f"TOKEN MEMORY: {token_hint}")

        trained_ctx = self.retrieve_trained_examples(new_user_message, top_k=1)
        if float(trained_ctx.get("best_score", 0.0)) >= 0.22 and trained_ctx.get("matches"):
            top_m = trained_ctx["matches"][0]
            q_snip = re.sub(r"\s+", " ", str(top_m.get("prompt") or "")).strip()[:90]
            a_snip = re.sub(r"\s+", " ", str(top_m.get("completion") or "")).strip()[:220]
            sections.append(f"TRAINED REFERENCE ({top_m.get('cluster')}): Q: {q_snip} | A: {a_snip}")

        user_clean = new_user_message.strip()
        if len(user_clean) > 900:
            user_clean = user_clean[:900] + "..."
        sections.append(f"USER [{now_iso()}]: {user_clean}")

        hints: list[str] = []
        if any(a.get("kind") == "image" for a in ordered_atts):
            hints.append("For photo edits output `IMAGE_EDIT: <filename>` + JSON.")
        hints.append("For code give 1 short natural line then runnable code in `FILE: path` + ``` fence.")
        sections.append(" ".join(hints))
        return "\n".join(sections)

    def retrieve_trained_examples(self, prompt_text: str, *, top_k: int = 2) -> dict:
        """Retrieve closest trained SFT examples from clustered GitHub training_corpus for fast/smart answers."""
        cls = classify_training_turn(prompt_text, "")
        cluster_id = str(cls.get("cluster") or "general_dialogue")
        q_tokens = tokenize_text(prompt_text, max_tokens=40)
        if not q_tokens or not self.training_corpus_dir.is_dir():
            return {"cluster": cluster_id, "best_score": 0.0, "matches": []}

        q_set = set(q_tokens)
        q_bigrams = {f"{q_tokens[i]}+{q_tokens[i + 1]}" for i in range(len(q_tokens) - 1)}

        candidate_files: list[Path] = []
        clusters_dir = self.training_corpus_dir / "clusters"
        primary_shard = clusters_dir / f"{cluster_id}.jsonl"
        if primary_shard.is_file():
            candidate_files.append(primary_shard)
        if cluster_id in ("coding_web_dev", "detailed_code_gen"):
            for extra in ("detailed_code_gen.jsonl", "coding_web_dev.jsonl"):
                ep = clusters_dir / extra
                if ep.is_file() and ep not in candidate_files:
                    candidate_files.append(ep)
        sft_all = self.training_corpus_dir / "sft_dataset.jsonl"
        if not candidate_files and sft_all.is_file():
            candidate_files.append(sft_all)

        scored: list[dict] = []
        seen_ids: set[str] = set()
        for fpath in candidate_files:
            try:
                lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            for line in lines[-250:]:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                rid = str(rec.get("id") or "")
                if rid and rid in seen_ids:
                    continue
                if rid:
                    seen_ids.add(rid)
                msgs = rec.get("messages") or []
                u_txt = ""
                a_txt = ""
                for m in msgs:
                    if m.get("role") == "user":
                        u_txt = str(m.get("content") or "")
                    elif m.get("role") == "assistant":
                        a_txt = str(m.get("content") or "")
                if not u_txt or not a_txt:
                    continue
                r_toks = list(rec.get("prompt_tokens") or tokenize_text(u_txt, max_tokens=40))
                if not r_toks:
                    continue
                r_set = set(r_toks)
                inter = len(q_set & r_set)
                if inter == 0:
                    continue
                union = max(1, len(q_set | r_set))
                jaccard = inter / union
                r_bigrams = {f"{r_toks[i]}+{r_toks[i + 1]}" for i in range(len(r_toks) - 1)}
                bi_score = (len(q_bigrams & r_bigrams) / max(1, len(q_bigrams | r_bigrams))) if q_bigrams and r_bigrams else 0.0
                score = round(min(1.0, 0.72 * jaccard + 0.28 * bi_score), 3)
                if score > 0.12:
                    scored.append(
                        {
                            "prompt": u_txt,
                            "completion": a_txt,
                            "cluster": str(rec.get("cluster") or cluster_id),
                            "score": score,
                            "has_code": ("```" in a_txt or "FILE:" in a_txt),
                        }
                    )

        scored.sort(key=lambda x: (-x["score"], -int(x["has_code"])))
        top_matches = scored[: max(1, top_k)]
        best_score = top_matches[0]["score"] if top_matches else 0.0
        return {"cluster": cluster_id, "best_score": best_score, "matches": top_matches}
