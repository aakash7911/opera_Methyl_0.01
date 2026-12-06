"""Lightweight GitHub Contents API sync for persisting per-user chats & project code."""

from __future__ import annotations

import base64
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

from storage import UserProjectStorage, sanitize_id


DEFAULT_GITHUB_REPO = "aakash7911/opera_Methyl_0.01"


class GitHubRepoSync:
    """Syncs `user_data/<user_id>/<chat_id>/` to GitHub when GITHUB_TOKEN is configured."""

    def __init__(self, token: str | None = None, repo: str | None = None) -> None:
        self.token = (token or os.getenv("GITHUB_TOKEN") or "").strip()
        self.repo = (repo or os.getenv("GITHUB_REPO") or DEFAULT_GITHUB_REPO).strip()

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.repo and "/" in self.repo)

    def _request(self, method: str, api_path: str, payload: dict | None = None) -> dict | list | None:
        url = f"https://api.github.com/repos/{self.repo}/{api_path.lstrip('/')}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "Methyl-AI-Studio",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else None

    def _upsert_file(self, repo_rel_path: str, content_bytes: bytes, message: str) -> None:
        api_path = f"contents/{repo_rel_path.lstrip('/')}"
        sha: str | None = None
        try:
            existing = self._request("GET", api_path)
            if isinstance(existing, dict):
                sha = existing.get("sha")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise

        payload: dict = {
            "message": message,
            "content": base64.b64encode(content_bytes).decode("ascii"),
        }
        if sha:
            payload["sha"] = sha
        self._request("PUT", api_path, payload=payload)

    def sync_chat(self, storage: UserProjectStorage, user_id: str, chat_id: str) -> bool:
        """Push chat.json and all project files for (user_id, chat_id) to GitHub."""
        if not self.enabled:
            return False

        uid = sanitize_id(user_id, "default")
        cid = sanitize_id(chat_id, "chat")
        cdir = storage.chat_dir(uid, cid)
        if not cdir.is_dir():
            return False

        for file_path in sorted(cdir.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.stat().st_size > 5 * 1024 * 1024:
                continue
            rel = file_path.relative_to(cdir).as_posix()
            repo_path = f"user_data/{uid}/{cid}/{rel}"
            self._upsert_file(
                repo_path,
                file_path.read_bytes(),
                message=f"Methyl sync [{uid}/{cid}]: {rel}",
            )
        return True

    def sync_chat_async(self, storage: UserProjectStorage, user_id: str, chat_id: str) -> None:
        if not self.enabled:
            return

        def _worker() -> None:
            try:
                self.sync_chat(storage, user_id, chat_id)
                print(f"[GITHUB SYNC] Synced user_data/{user_id}/{chat_id}", flush=True)
            except Exception as exc:
                print(f"[GITHUB SYNC WARN] {exc}", flush=True)

        threading.Thread(target=_worker, daemon=True).start()

    def restore_user_data(self, storage: UserProjectStorage, user_id: str) -> int:
        """Pull saved chats & files for `user_id` from GitHub if missing locally."""
        if not self.enabled:
            return 0
        uid = sanitize_id(user_id, "default")
        restored = 0
        try:
            entries = self._request("GET", f"contents/user_data/{uid}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return 0
            raise
        if not isinstance(entries, list):
            return 0

        for chat_entry in entries:
            if chat_entry.get("type") != "dir":
                continue
            cid = chat_entry.get("name")
            if not cid:
                continue
            restored += self._download_dir_recursive(
                f"user_data/{uid}/{cid}",
                storage.chat_dir(uid, cid),
            )
        return restored

    def _download_dir_recursive(self, repo_dir: str, local_dir: Path) -> int:
        entries = self._request("GET", f"contents/{repo_dir}")
        if not isinstance(entries, list):
            return 0
        count = 0
        local_dir.mkdir(parents=True, exist_ok=True)
        for item in entries:
            itype = item.get("type")
            name = item.get("name")
            if not name:
                continue
            if itype == "dir":
                count += self._download_dir_recursive(f"{repo_dir}/{name}", local_dir / name)
            elif itype == "file":
                target = local_dir / name
                if target.exists():
                    continue
                detail = self._request("GET", f"contents/{repo_dir}/{name}")
                if isinstance(detail, dict) and detail.get("content"):
                    raw_bytes = base64.b64decode(detail["content"])
                    target.write_bytes(raw_bytes)
                    count += 1
        return count
