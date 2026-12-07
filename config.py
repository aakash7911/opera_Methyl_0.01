"""Configuration for the Gemini Browser Code Generator workflow."""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def default_headless() -> bool:
    """Use headless Chromium in Docker/cloud Linux containers without a display."""
    if os.getenv("HEADLESS", "").lower() in ("1", "true", "yes"):
        return True
    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        return True
    return False


def default_files_per_chat() -> int:
    """Use 1 prompt per fresh tab on low-memory headless Linux containers to avoid OOM."""
    if default_headless():
        return 1
    return 6


@dataclass
class WorkflowConfig:
    """Runtime settings for browser connection and multi-step code generation."""

    gemini_url: str = "https://gemini.google.com/app"
    cdp_url: str = "http://127.0.0.1:9222"
    profile_dir: Path = field(default_factory=lambda: BASE_DIR / ".browser_profile")
    output_root: Path = field(default_factory=lambda: BASE_DIR / "generated_projects")
    browser_channel: str | None = "chrome"  # Falls back to Playwright Chromium if missing
    headless: bool = field(default_factory=default_headless)

    # Generation & reliability controls (tuned for maximum speed)
    response_timeout_sec: int = 240
    response_start_timeout_sec: int = 45
    poll_interval_sec: float = 0.08
    stable_checks_required: int = 1
    delay_between_prompts_sec: float = 0.0
    max_continuations_per_file: int = 4
    files_per_chat_session: int = field(default_factory=default_files_per_chat)  # Rotate to a fresh chat periodically to keep context sharp
    rotate_after_blueprint: bool = field(default_factory=default_headless)
    auto_fix_python_syntax: bool = True
