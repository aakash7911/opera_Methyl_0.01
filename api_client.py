"""Cloud/test clients implementing the same interface as GeminiBrowserClient."""

from __future__ import annotations

import json
import os
import re


class GeminiAPIClient:
    """Optional Gemini API client (works cleanly on Render via GEMINI_API_KEY)."""

    def __init__(self, api_key: str | None = None, model: str = "gemini-2.5-pro") -> None:
        resolved_key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
        if not resolved_key:
            raise ValueError("GEMINI_API_KEY missing. Set it in Render Environment or UI field.")
        from google import genai

        self._client = genai.Client(api_key=resolved_key)
        self._model = model
        self._history: list[str] = []

    def new_chat(self) -> None:
        self._history.clear()

    def ask(self, prompt: str) -> str:
        context_block = "\n\n---\n\n".join(self._history[-6:])
        full_prompt = f"{context_block}\n\n{prompt}" if context_block else prompt
        response = self._client.models.generate_content(model=self._model, contents=full_prompt)
        text = (response.text or "").strip()
        self._history.append(f"USER:\n{prompt}\n\nASSISTANT:\n{text}")
        return text


class DemoTestClient:
    """Built-in dry-run client for testing the Web UI & workflow on Render with zero credentials."""

    def __init__(self) -> None:
        self.turns = 0

    def new_chat(self) -> None:
        return None

    def ask(self, prompt: str) -> str:
        self.turns += 1
        if "Respond with ONLY a valid JSON object" in prompt:
            match = re.search(r"USER REQUEST:\s*(.+?)(?:\n\nRespond with ONLY|$)", prompt, re.DOTALL)
            req = (match.group(1).strip() if match else "sample_app")[:80]
            plan = {
                "project_name": "demo_test_project",
                "summary": f"Demo generated starter project for: {req}",
                "architecture_notes": "Clean Python CLI + helper module generated in Demo Test Mode.",
                "files": [
                    {
                        "path": "utils.py",
                        "purpose": "Helper functions for formatting and validation",
                        "depends_on": [],
                    },
                    {
                        "path": "main.py",
                        "purpose": "CLI entry point using utils.py",
                        "depends_on": ["utils.py"],
                    },
                    {
                        "path": "README.md",
                        "purpose": "Run instructions for the demo project",
                        "depends_on": [],
                    },
                ],
            }
            return f"```json\n{json.dumps(plan, indent=2)}\n```"

        if "Generate the COMPLETE file `utils.py`" in prompt:
            return (
                '```python\n"""Helper utilities generated in Demo Test Mode."""\n\n'
                'def format_banner(title: str) -> str:\n'
                '    line = "=" * max(10, len(title) + 4)\n'
                '    return f"{line}\\n  {title}\\n{line}"\n'
                "```\n"
            )

        if "Generate the COMPLETE file `main.py`" in prompt:
            return (
                '```python\n"""Entry point generated in Demo Test Mode."""\n\n'
                "from utils import format_banner\n\n\n"
                'def main() -> None:\n'
                '    print(format_banner("Opera Methyl Demo App Running!"))\n\n\n'
                'if __name__ == "__main__":\n'
                "    main()\n"
                "```\n"
            )

        return (
            "```markdown\n# Demo Test Project\n\n"
            "Generated via Opera Methyl Web UI (Demo Mode).\n\n"
            "Run:\n\n    python3 main.py\n```\n"
        )
