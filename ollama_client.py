"""Fast local/LAN Ollama client so Methyl can respond in ~1-2s offline without Chromium."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable


class OllamaClient:
    """Zero-dependency HTTP client for Ollama (/api/tags and streaming /api/chat)."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        on_stream_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").strip().rstrip("/")
        self.preferred_model = (model or os.getenv("OLLAMA_MODEL") or "methyl").strip()
        self.on_stream_fn = on_stream_fn
        self._resolved_model: str | None = None

    @property
    def enabled(self) -> bool:
        """Fast probe (<350ms on localhost) returning True only when an Ollama server has a ready model."""
        # Skip localhost probing in Render cloud containers unless OLLAMA_BASE_URL is explicitly set
        if os.getenv("RENDER") and not os.getenv("OLLAMA_BASE_URL"):
            return False
        return self.resolve_model() is not None

    def list_models(self) -> list[str]:
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=0.6) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            models = data.get("models") or []
            return [str(m.get("name") or "").strip() for m in models if isinstance(m, dict) and m.get("name")]
        except Exception:
            return []

    def resolve_model(self) -> str | None:
        if self._resolved_model:
            return self._resolved_model
        available = self.list_models()
        if not available:
            return None
        pref_low = self.preferred_model.lower()
        for name in available:
            if name.lower() == pref_low or name.lower().startswith(pref_low + ":"):
                self._resolved_model = name
                return name
        for candidate in ("methyl", "qwen2.5:1.5b", "qwen2.5:3b", "qwen2.5:7b", "llama3.2:1b", "llama3.2:3b"):
            for name in available:
                if name.lower().startswith(candidate):
                    self._resolved_model = name
                    return name
        self._resolved_model = available[0]
        return available[0]

    def ask(self, prompt: str, image_paths: list | None = None) -> str:
        """Send prompt to local Ollama /api/chat and stream tokens live."""
        model = self.resolve_model()
        if not model:
            raise RuntimeError("Ollama server reachable nahi hai ya koi model downloaded nahi hai.")

        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
        }
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        chunks: list[str] = []
        with urllib.request.urlopen(req, timeout=120) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                msg = ev.get("message") or {}
                delta = str(msg.get("content") or "")
                if delta:
                    chunks.append(delta)
                    if self.on_stream_fn is not None:
                        self.on_stream_fn("".join(chunks))
                if ev.get("done"):
                    break
        full = "".join(chunks).strip()
        if not full:
            raise RuntimeError("Ollama returned an empty response.")
        return full
