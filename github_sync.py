"""Lightweight GitHub Contents API sync for persisting per-user chats, docs, photos & project code."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

from config import BASE_DIR
from storage import UserProjectStorage, sanitize_id


DEFAULT_GITHUB_REPO = "aakash7911/opera_Methyl_0.01"
RUNTIME_AUTH_FILE = Path("/tmp/methyl_runtime_auth.json")
_SYNC_LOCK = threading.Lock()


def _read_env_fallback(key: str) -> str:
    val = (os.getenv(key) or "").strip().strip("\"'")
    if val:
        return val
    env_file = BASE_DIR / ".env"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                k, _, v = stripped.partition("=")
                if k.strip() == key:
                    return v.strip().strip("\"'")
        except Exception:
            pass
    return ""


def _read_runtime_github_cfg() -> tuple[str, str]:
    if RUNTIME_AUTH_FILE.is_file():
        try:
            data = json.loads(RUNTIME_AUTH_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return str(data.get("github_token") or "").strip(), str(data.get("github_repo") or "").strip()
        except Exception:
            pass
    return "", ""


class GitHubRepoSync:
    """Syncs `user_data/<user_id>/<chat_id>/` to GitHub via Contents API."""

    def __init__(self, token: str | None = None, repo: str | None = None) -> None:
        self._explicit_token = token.strip() if isinstance(token, str) else None
        self._explicit_repo = repo.strip() if isinstance(repo, str) else None
        self._synced_hashes: dict[str, str] = {}
        self.last_error: str | None = None

    @property
    def token(self) -> str:
        if self._explicit_token is not None:
            return self._explicit_token
        rt_tok, _ = _read_runtime_github_cfg()
        return _read_env_fallback("GITHUB_TOKEN") or _read_env_fallback("GH_TOKEN") or rt_tok

    @property
    def repo(self) -> str:
        if self._explicit_repo:
            return self._explicit_repo
        _, rt_repo = _read_runtime_github_cfg()
        return _read_env_fallback("GITHUB_REPO") or rt_repo or DEFAULT_GITHUB_REPO

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.repo and "/" in self.repo)

    def configure(self, token: str, repo: str | None = None) -> None:
        self._explicit_token = token.strip()
        if repo and "/" in repo:
            self._explicit_repo = repo.strip()
        self._synced_hashes.clear()
        self.last_error = None

    def _auth_header_value(self) -> str:
        tok = self.token
        if tok.startswith(("ghp_", "gho_", "ghu_", "ghs_", "ghr_")):
            return f"token {tok}"
        return f"Bearer {tok}"

    def _request(self, method: str, api_path: str, payload: dict | None = None) -> dict | list | None:
        url = f"https://api.github.com/repos/{self.repo}/{api_path.lstrip('/')}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": self._auth_header_value(),
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "Methyl-AI-Studio",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else None

    @staticmethod
    def _explain_http_error(exc: urllib.error.HTTPError) -> str:
        raw = ""
        try:
            raw = exc.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        msg = raw
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("message"):
                msg = str(parsed["message"])
        except Exception:
            pass
        hint = ""
        if exc.code == 403:
            hint = " -> Render GITHUB_TOKEN needs 'Contents: Read and write' permission (Fine-grained PAT) or 'repo' scope (Classic PAT)."
        return f"GitHub HTTP {exc.code}: {msg or exc.reason}{hint}"

    def verify_connection(self) -> dict:
        """Verify token & push permission against the configured GitHub repository."""
        if not self.enabled:
            return {"ok": False, "error": "GITHUB_TOKEN not configured."}
        try:
            info = self._request("GET", "")
            perms = info.get("permissions", {}) if isinstance(info, dict) else {}
            return {
                "ok": True,
                "repo": self.repo,
                "push": bool(perms.get("push", True)),
            }
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:200]
            return {"ok": False, "error": f"GitHub HTTP {exc.code}: {detail}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _upsert_file(self, repo_rel_path: str, content_bytes: bytes, message: str) -> bool:
        digest = hashlib.sha256(content_bytes).hexdigest()
        cache_key = f"{self.repo}:{repo_rel_path}"
        if self._synced_hashes.get(cache_key) == digest:
            return False

        api_path = f"contents/{repo_rel_path.lstrip('/')}"
        for attempt in (1, 2):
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
            try:
                self._request("PUT", api_path, payload=payload)
                self._synced_hashes[cache_key] = digest
                return True
            except urllib.error.HTTPError as exc:
                if attempt == 1 and exc.code in (409, 422):
                    continue
                raise RuntimeError(self._explain_http_error(exc)) from exc
        return False

    def sync_training_corpus(self, storage: UserProjectStorage) -> int:
        """Push changed global training_corpus/ SFT clusters, vocab & manifest to GitHub ([skip ci])."""
        if not self.enabled:
            return 0
        corpus_dir = getattr(storage, "training_corpus_dir", None)
        if corpus_dir is None or not corpus_dir.is_dir():
            return 0
        uploaded = 0
        with _SYNC_LOCK:
            for cf in sorted(corpus_dir.rglob("*")):
                if not cf.is_file() or cf.stat().st_size > 5 * 1024 * 1024:
                    continue
                c_rel = cf.relative_to(corpus_dir).as_posix()
                if self._upsert_file(
                    f"training_corpus/{c_rel}",
                    cf.read_bytes(),
                    message=f"Methyl AI corpus cluster: {c_rel} [skip ci]",
                ):
                    uploaded += 1
        return uploaded

    def restore_training_corpus(self, storage: UserProjectStorage) -> int:
        """Pull latest clustered AI training_corpus/ files from GitHub when missing or larger remotely."""
        if not self.enabled:
            return 0
        corpus_dir = getattr(storage, "training_corpus_dir", None)
        if corpus_dir is None:
            return 0
        try:
            return self._download_dir_recursive("training_corpus", corpus_dir)
        except Exception:
            return 0

    def sync_chat(self, storage: UserProjectStorage, user_id: str, chat_id: str) -> bool:
        """Push chat.json, attachments, and project files for (user_id, chat_id) to GitHub."""
        if not self.enabled:
            return False

        uid = sanitize_id(user_id, "default")
        cid = sanitize_id(chat_id, "chat")
        cdir = storage.chat_dir(uid, cid)
        if not cdir.is_dir():
            return False

        with _SYNC_LOCK:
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
                    message=f"Methyl sync [{uid}/{cid}]: {rel} [skip ci]",
                )
            tb_path = storage.token_brain_path(uid)
            if tb_path.is_file() and tb_path.stat().st_size <= 5 * 1024 * 1024:
                self._upsert_file(
                    f"user_data/{uid}/token_brain.json",
                    tb_path.read_bytes(),
                    message=f"Methyl token brain [{uid}]: token_brain.json [skip ci]",
                )
            train_dir = storage.training_dir(uid)
            if train_dir.is_dir():
                for tf in sorted(train_dir.rglob("*")):
                    if not tf.is_file() or tf.stat().st_size > 5 * 1024 * 1024:
                        continue
                    t_rel = tf.relative_to(train_dir).as_posix()
                    self._upsert_file(
                        f"user_data/{uid}/training/{t_rel}",
                        tf.read_bytes(),
                        message=f"Methyl AI cluster train [{uid}]: {t_rel} [skip ci]",
                    )
            acc_path = storage.account_path(uid)
            if acc_path.is_file() and acc_path.stat().st_size <= 1 * 1024 * 1024:
                self._upsert_file(
                    f"user_data/{uid}/account.json",
                    acc_path.read_bytes(),
                    message=f"Methyl account [{uid}]: account.json [skip ci]",
                )
            sch_path = storage.schedules_path(uid)
            if sch_path.is_file() and sch_path.stat().st_size <= 1 * 1024 * 1024:
                self._upsert_file(
                    f"user_data/{uid}/schedules.json",
                    sch_path.read_bytes(),
                    message=f"Methyl schedules [{uid}]: schedules.json [skip ci]",
                )
        self.sync_training_corpus(storage)
        self.last_error = None
        return True

    def sync_user_data(self, storage: UserProjectStorage, user_id: str) -> dict:
        """Sync all chats & project files for `user_id` to GitHub immediately."""
        if not self.enabled:
            return {"synced_chats": 0, "error": "GITHUB_TOKEN not set"}
        chats = storage.list_chats(user_id)
        synced = 0
        errors: list[str] = []
        for c in chats:
            cid = c.get("chat_id")
            if not cid:
                continue
            try:
                if self.sync_chat(storage, user_id, cid):
                    synced += 1
            except urllib.error.HTTPError as exc:
                err_msg = self._explain_http_error(exc)
                self.last_error = err_msg
                errors.append(f"{cid}: {err_msg}")
            except Exception as exc:
                err_msg = str(exc)
                self.last_error = err_msg
                errors.append(f"{cid}: {err_msg}")
        return {"synced_chats": synced, "errors": errors}

    def sync_chat_async(self, storage: UserProjectStorage, user_id: str, chat_id: str) -> None:
        if not self.enabled:
            return

        def _worker() -> None:
            try:
                self.sync_chat(storage, user_id, chat_id)
                print(f"[GITHUB SYNC] Synced user_data/{user_id}/{chat_id}", flush=True)
            except urllib.error.HTTPError as exc:
                msg = self._explain_http_error(exc)
                self.last_error = msg
                print(f"[GITHUB SYNC WARN] {msg}", flush=True)
            except Exception as exc:
                self.last_error = str(exc)
                print(f"[GITHUB SYNC WARN] {exc}", flush=True)

        threading.Thread(target=_worker, daemon=True).start()

    def sync_account(self, storage: UserProjectStorage, user_id: str) -> bool:
        """Push user_data/<uid>/account.json to GitHub immediately so cross-device QR works right away."""
        if not self.enabled:
            return False
        uid = sanitize_id(user_id, "default")
        acc_path = storage.account_path(uid)
        if not acc_path.is_file():
            return False
        with _SYNC_LOCK:
            self._upsert_file(
                f"user_data/{uid}/account.json",
                acc_path.read_bytes(),
                message=f"Methyl account [{uid}]: account.json [skip ci]",
            )
        self.sync_training_corpus(storage)
        self.last_error = None
        return True

    def sync_account_async(self, storage: UserProjectStorage, user_id: str) -> None:
        if not self.enabled:
            return

        def _worker() -> None:
            try:
                self.sync_account(storage, user_id)
            except Exception as exc:
                self.last_error = str(exc)

        threading.Thread(target=_worker, daemon=True).start()

    def sync_schedules(self, storage: UserProjectStorage, user_id: str) -> bool:
        """Push user_data/<uid>/schedules.json to GitHub so time-based rules live in cloud before execution."""
        if not self.enabled:
            return False
        uid = sanitize_id(user_id, "default")
        sch_path = storage.schedules_path(uid)
        if not sch_path.is_file():
            return False
        with _SYNC_LOCK:
            self._upsert_file(
                f"user_data/{uid}/schedules.json",
                sch_path.read_bytes(),
                message=f"Methyl schedules [{uid}]: schedules.json [skip ci]",
            )
        self.sync_training_corpus(storage)
        self.last_error = None
        return True

    def sync_schedules_async(self, storage: UserProjectStorage, user_id: str) -> None:
        if not self.enabled:
            return

        def _worker() -> None:
            try:
                self.sync_schedules(storage, user_id)
            except Exception as exc:
                self.last_error = str(exc)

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
            try:
                etype = chat_entry.get("type")
                cname = chat_entry.get("name")
                if not cname:
                    continue
                if etype == "file" and cname in ("token_brain.json", "account.json", "schedules.json"):
                    target_map = {
                        "token_brain.json": storage.token_brain_path(uid),
                        "account.json": storage.account_path(uid),
                        "schedules.json": storage.schedules_path(uid),
                    }
                    target = target_map[cname]
                    remote_size = int(chat_entry.get("size") or 0)
                    if not target.exists() or remote_size > target.stat().st_size:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        detail = self._request("GET", f"contents/user_data/{uid}/{cname}")
                        if isinstance(detail, dict) and detail.get("content"):
                            target.write_bytes(base64.b64decode(detail["content"]))
                            restored += 1
                    continue
                if etype != "dir":
                    continue
                restored += self._download_dir_recursive(
                    f"user_data/{uid}/{cname}",
                    storage.chat_dir(uid, cname),
                )
            except Exception:
                continue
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
                remote_size = int(item.get("size") or 0)
                if target.exists() and remote_size <= target.stat().st_size:
                    continue
                detail = self._request("GET", f"contents/{repo_dir}/{name}")
                if isinstance(detail, dict):
                    if detail.get("content"):
                        target.write_bytes(base64.b64decode(detail["content"]))
                        count += 1
                    elif detail.get("download_url"):
                        req = urllib.request.Request(
                            str(detail["download_url"]),
                            headers={"Authorization": f"Bearer {self.token}", "User-Agent": "Methyl-AI-Studio"},
                        )
                        with urllib.request.urlopen(req, timeout=20) as resp:
                            target.write_bytes(resp.read())
                            count += 1
        return count
