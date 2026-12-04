"""Unit tests for code parsing, continuation stitching, and workflow orchestration."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from code_utils import (
    check_python_syntax,
    extract_code_and_truncation,
    parse_blueprint_json,
    parse_multi_file_response,
    resolve_safe_path,
    stitch_continuation,
    summarize_code_file,
)
from config import WorkflowConfig
from workflow import CodeGenerationWorkflow


class FakeGeminiClient:
    """In-memory mock of GeminiBrowserClient for deterministic workflow testing."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.prompts_received: list[str] = []
        self.new_chat_calls = 0

    def ask(self, prompt: str) -> str:
        self.prompts_received.append(prompt)
        if not self.responses:
            raise AssertionError("FakeGeminiClient ran out of mocked responses")
        return self.responses.pop(0)

    def new_chat(self) -> None:
        self.new_chat_calls += 1


class TestCodeUtils(unittest.TestCase):
    def test_parse_blueprint_json_extracts_and_deduplicates(self) -> None:
        raw = """Here is your plan:
```json
{
  "project_name": "My Cool App!",
  "summary": "A test app.",
  "architecture_notes": "Python 3",
  "files": [
    {"path": "app/core.py", "purpose": "Core logic", "depends_on": []},
    {"path": "app/core.py", "purpose": "Duplicate", "depends_on": []},
    {"path": "main.py", "purpose": "Entrypoint", "depends_on": ["app/core.py"]}
  ]
}
```
"""
        plan = parse_blueprint_json(raw)
        self.assertEqual(plan["project_name"], "my_cool_app")
        self.assertEqual(len(plan["files"]), 2)
        self.assertEqual(plan["files"][1]["depends_on"], ["app/core.py"])

    def test_resolve_safe_path_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            safe = resolve_safe_path(root, "src/app.py")
            self.assertTrue(str(safe).startswith(str(root.resolve())))
            with self.assertRaises(ValueError):
                resolve_safe_path(root, "../../etc/passwd")

    def test_extract_and_stitch_truncated_continuation(self) -> None:
        part1 = """```python
def greet(name: str) -> str:
    msg = f"Hello, {name}"
    return msg"""
        code1, truncated1 = extract_code_and_truncation(part1)
        self.assertTrue(truncated1)

        part2 = """```python
    msg = f"Hello, {name}"
    return msg

def bye() -> str:
    return "bye"
```"""
        merged, truncated2 = stitch_continuation(code1, part2)
        self.assertFalse(truncated2)
        self.assertEqual(merged.count('msg = f"Hello, {name}"'), 1)
        self.assertIn('def bye() -> str:', merged)

    def test_summarize_and_syntax_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            py_file = Path(tmp) / "sample.py"
            code = "class Service:\n    def run(self):\n        return 1\n\ndef helper(x):\n    return x\n"
            py_file.write_text(code, encoding="utf-8")
            self.assertIsNone(check_python_syntax(py_file))
            summary = summarize_code_file("sample.py", code)
            self.assertIn("class Service [run]", summary)
            self.assertIn("def helper(x)", summary)

            bad_file = Path(tmp) / "bad.py"
            bad_file.write_text("def broken(:\n    pass\n", encoding="utf-8")
            self.assertIsNotNone(check_python_syntax(bad_file))


class TestCodeGenerationWorkflow(unittest.TestCase):
    def test_end_to_end_generation_continuation_autofix_and_rotation(self) -> None:
        blueprint_json = json.dumps(
            {
                "project_name": "demo_calc",
                "summary": "Demo calculator",
                "architecture_notes": "Pure Python",
                "files": [
                    {"path": "calc.py", "purpose": "Add function", "depends_on": []},
                    {"path": "main.py", "purpose": "CLI runner", "depends_on": ["calc.py"]},
                ],
            }
        )
        responses = [
            f"```json\n{blueprint_json}\n```",
            # File 1 (truncated on first response)
            "```python\ndef add(a: int, b: int) -> int:\n    total = a + b",
            # File 1 continuation
            "```python\n    total = a + b\n    return total\n```",
            # File 2 (with deliberate syntax error first, then fixed)
            "```python\nfrom calc import add\ndef run(:\n    print(add(2, 3))\n```",
            "```python\nfrom calc import add\ndef run() -> None:\n    print(add(2, 3))\n```",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            cfg = WorkflowConfig(
                output_root=Path(tmp),
                files_per_chat_session=1,  # Trigger rotation between file 1 and file 2
                max_continuations_per_file=3,
                auto_fix_python_syntax=True,
            )
            fake_client = FakeGeminiClient(responses)
            workflow = CodeGenerationWorkflow(client=fake_client, config=cfg)  # type: ignore[arg-type]

            project_dir = workflow.run_new_project("Build a demo calculator")
            self.assertEqual(fake_client.new_chat_calls, 1)

            calc_text = (project_dir / "calc.py").read_text(encoding="utf-8")
            self.assertIn("return total", calc_text)
            self.assertIsNone(check_python_syntax(project_dir / "calc.py"))

            main_text = (project_dir / "main.py").read_text(encoding="utf-8")
            self.assertIn("def run() -> None:", main_text)
            self.assertIsNone(check_python_syntax(project_dir / "main.py"))

            manifest = json.loads((project_dir / ".gemini_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["completed_files"], ["calc.py", "main.py"])

    def test_fast_single_shot_parses_multi_file_output(self) -> None:
        raw_reply = (
            "FILE: index.html\n"
            "```html\n"
            "<!doctype html><html><body>Login</body></html>\n"
            "```\n\n"
            "FILE: styles.css\n"
            "```css\n"
            "body { margin: 0; }\n"
            "```\n"
        )
        parsed = parse_multi_file_response(raw_reply)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0][0], "index.html")
        self.assertEqual(parsed[1][0], "styles.css")

        with tempfile.TemporaryDirectory() as tmp:
            cfg = WorkflowConfig(output_root=Path(tmp))
            fake_client = FakeGeminiClient([raw_reply])
            seen_dirs: list[Path] = []
            workflow = CodeGenerationWorkflow(
                client=fake_client,  # type: ignore[arg-type]
                config=cfg,
                on_project_dir=seen_dirs.append,
            )
            project_dir = workflow.run_fast_single_shot("login page", project_name_override="fast_login")
            self.assertEqual(seen_dirs, [project_dir])
            self.assertTrue((project_dir / "index.html").exists())
            self.assertTrue((project_dir / "styles.css").exists())

    def test_large_prompt_auto_chunks_to_multi_file_workflow(self) -> None:
        bp = json.dumps(
            {
                "project_name": "big_app",
                "summary": "Big app",
                "architecture_notes": "Python",
                "files": [{"path": "app.py", "purpose": "Main", "depends_on": []}],
            }
        )
        responses = [f"```json\n{bp}\n```", "```python\nprint('ok')\n```"]
        huge_prompt = "Build feature X. " * 200  # > 2500 chars
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WorkflowConfig(output_root=Path(tmp))
            fake_client = FakeGeminiClient(responses)
            workflow = CodeGenerationWorkflow(client=fake_client, config=cfg)  # type: ignore[arg-type]
            project_dir = workflow.run_fast_single_shot(huge_prompt)
            self.assertEqual(project_dir.name, "big_app")
            self.assertTrue((project_dir / "app.py").exists())


if __name__ == "__main__":
    unittest.main()
