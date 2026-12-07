"""Optional ultra-fast streaming Gemini API client (~0.5s responses, zero Chromium RAM) when GEMINI_API_KEY is set."""

from __future__ import annotations

import base64
from collections.abc import Callable
import json
import os
from pathlib import Path
import urllib.error
import urllib.request

from document_utils import guess_mime_type


def load_runtime_api_key() -> str:
    env_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if env_key:
        return env_key
    auth_file = Path("/tmp/methyl_runtime_auth.json")
    if auth_file.is_file():
        try:
            data = json.loads(auth_file.read_text(encoding="utf-8"))
            return str(data.get("api_key") or "").strip()
        except Exception:
            pass
    return ""


class FastGeminiApiClient:
    """Streams responses from Google's Gemini REST API using stdlib urllib (zero extra dependencies)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        on_stream_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.api_key = (api_key or load_runtime_api_key()).strip()
        self.model = (model or os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
        self.on_stream_fn = on_stream_fn

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def new_chat(self) -> None:
        return None

    def ask(self, prompt: str, image_paths: list[Path] | None = None) -> str:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        parts: list[dict] = [{"text": prompt}]
        for p in image_paths or []:
            if p.exists() and p.stat().st_size <= 8 * 1024 * 1024:
                b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": guess_mime_type(p.name),
                            "data": b64,
                        }
                    }
                )

        payload = json.dumps({"contents": [{"parts": parts}]}).encode("utf-8")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:streamGenerateContent?alt=sse&key={self.api_key}"
        )
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        )

        chunks: list[str] = []
        with urllib.request.urlopen(req, timeout=60) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line.startswith("data:"):
                    continue
                json_part = line[5:].strip()
                if not json_part or json_part == "[DONE]":
                    continue
                try:
                    obj = json.loads(json_part)
                    cands = obj.get("candidates") or []
                    if not cands:
                        continue
                    c_parts = (cands[0].get("content") or {}).get("parts") or []
                    delta = "".join(str(cp.get("text") or "") for cp in c_parts)
                    if delta:
                        chunks.append(delta)
                        if self.on_stream_fn is not None:
                            self.on_stream_fn("".join(chunks))
                except Exception:
                    continue

        return "".join(chunks).strip()
