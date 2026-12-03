"""Configuration for the Gemini Browser Code Generator workflow."""

from dataclasses import dataclass, field
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


@dataclass
class WorkflowConfig:
    """Runtime settings for browser connection and multi-step code generation."""

    gemini_url: str = "https://gemini.google.com/app"
    cdp_url: str = "http://127.0.0.1:9222"
    profile_dir: Path = field(default_factory=lambda: BASE_DIR / ".browser_profile")
    output_root: Path = field(default_factory=lambda: BASE_DIR / "generated_projects")
    browser_channel: str | None = "chrome"  # Falls back to Playwright Chromium if missing
    headless: bool = False  # Visible browser required for manual login & Gemini Pro selection

    # Generation & reliability controls
    response_timeout_sec: int = 240
    poll_interval_sec: float = 1.5
    stable_checks_required: int = 3
    delay_between_prompts_sec: float = 2.5
    max_continuations_per_file: int = 4
    files_per_chat_session: int = 6  # Rotate to a fresh chat periodically to keep context sharp
    auto_fix_python_syntax: bool = True
