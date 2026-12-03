"""Parsing, code extraction, continuation stitching, and validation helpers."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path


FENCE_OPEN_RE = re.compile(r"```[a-zA-Z0-9_+-]*\n")


def sanitize_project_name(name: str) -> str:
    """Convert an arbitrary project title into a safe folder name."""
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return slug or "generated_project"


def resolve_safe_path(project_root: Path, relative_path: str) -> Path:
    """Resolve a generated relative file path safely inside project_root."""
    cleaned = relative_path.strip().lstrip("/\\")
    target = (project_root / cleaned).resolve()
    root_resolved = project_root.resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise ValueError(f"Unsafe file path outside project directory: {relative_path!r}")
    return target


def parse_blueprint_json(raw_text: str) -> dict:
    """Extract and validate the JSON architecture blueprint from Gemini's response."""
    candidates: list[str] = []

    fenced = re.findall(r"```(?:json)?\s*\n(.*?)```", raw_text, flags=re.DOTALL | re.IGNORECASE)
    candidates.extend(fenced)

    first_brace = raw_text.find("{")
    last_brace = raw_text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(raw_text[first_brace : last_brace + 1])

    data: dict | None = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate.strip())
            if isinstance(parsed, dict) and isinstance(parsed.get("files"), list):
                data = parsed
                break
        except json.JSONDecodeError:
            continue

    if data is None:
        raise ValueError("Could not parse a valid JSON blueprint with a 'files' list from Gemini output.")

    normalized_files: list[dict] = []
    seen_paths: set[str] = set()
    for item in data["files"]:
        if isinstance(item, str):
            path_str = item.strip()
            purpose = "Implement module"
            depends_on: list[str] = []
        elif isinstance(item, dict) and item.get("path"):
            path_str = str(item["path"]).strip()
            purpose = str(item.get("purpose", "Implement module")).strip()
            deps = item.get("depends_on") or []
            depends_on = [str(d).strip() for d in deps if str(d).strip()]
        else:
            continue

        if not path_str or path_str in seen_paths:
            continue
        seen_paths.add(path_str)
        normalized_files.append(
            {
                "path": path_str,
                "purpose": purpose,
                "depends_on": depends_on,
            }
        )

    if not normalized_files:
        raise ValueError("Blueprint JSON contained zero valid file entries.")

    return {
        "project_name": sanitize_project_name(str(data.get("project_name", "generated_project"))),
        "summary": str(data.get("summary", "")).strip(),
        "architecture_notes": str(data.get("architecture_notes", "")).strip(),
        "files": normalized_files,
    }


def extract_code_and_truncation(raw_text: str) -> tuple[str, bool]:
    """Extract the largest/primary code block and report if the closing fence is missing."""
    text = raw_text.strip()
    matches = list(FENCE_OPEN_RE.finditer(text))
    if not matches:
        return text, False

    best_code = ""
    best_truncated = False

    for idx, match in enumerate(matches):
        start = match.end()
        next_fence_pos = text.find("```", start)
        if next_fence_pos == -1:
            chunk = text[start:]
            is_truncated = True
        else:
            chunk = text[start:next_fence_pos]
            is_truncated = False

        if len(chunk) >= len(best_code):
            best_code = chunk
            best_truncated = is_truncated

        # If the final block is unclosed, prefer checking whether it's the main code block
        if idx == len(matches) - 1 and is_truncated and len(chunk) > 0 and not best_code:
            best_code = chunk
            best_truncated = True

    return best_code.rstrip() + "\n", best_truncated


def stitch_continuation(existing_code: str, next_chunk_raw: str) -> tuple[str, bool]:
    """Merge a continuation response onto existing_code, removing overlapping boundary lines."""
    chunk_code, still_truncated = extract_code_and_truncation(next_chunk_raw)
    chunk_clean = chunk_code.strip("\n")
    if not chunk_clean.strip():
        return existing_code, False

    existing_lines = existing_code.rstrip("\n").splitlines()
    new_lines = chunk_clean.splitlines()

    # Detect up to 10 overlapping lines if Gemini repeated trailing lines before continuing
    max_overlap = min(10, len(existing_lines), len(new_lines))
    overlap = 0
    for k in range(max_overlap, 0, -1):
        if existing_lines[-k:] == new_lines[:k]:
            overlap = k
            break

    merged_lines = existing_lines + new_lines[overlap:]
    return "\n".join(merged_lines).rstrip() + "\n", still_truncated


def summarize_code_file(rel_path: str, code: str, max_chars: int = 900) -> str:
    """Create a compact interface summary (classes/functions/exports) for downstream prompts."""
    if rel_path.endswith(".py"):
        try:
            tree = ast.parse(code)
            items: list[str] = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = [a.arg for a in node.args.args]
                    items.append(f"def {node.name}({', '.join(args)})")
                elif isinstance(node, ast.ClassDef):
                    methods = [
                        m.name
                        for m in node.body
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                    ]
                    items.append(f"class {node.name} [{', '.join(methods[:8])}]")
            if items:
                summary = f"{rel_path}: " + "; ".join(items)
                return summary[:max_chars]
        except SyntaxError:
            pass

    # Generic summary for JS/TS/SQL/HTML/etc.
    sig_lines = [
        line.strip()
        for line in code.splitlines()
        if re.match(
            r"^(export\s+|async\s+function\s+|function\s+|class\s+|interface\s+|type\s+|const\s+\w+\s*=|CREATE\s+TABLE)",
            line.strip(),
        )
    ]
    if sig_lines:
        return f"{rel_path}: " + " | ".join(sig_lines)[:max_chars]
    line_count = len(code.splitlines())
    return f"{rel_path}: ({line_count} lines implemented)"


def check_python_syntax(file_path: Path) -> str | None:
    """Return None if valid Python syntax, otherwise return a concise error description."""
    if file_path.suffix != ".py":
        return None
    source = file_path.read_text(encoding="utf-8")
    try:
        compile(source, str(file_path), "exec")
        return None
    except SyntaxError as exc:
        return f"SyntaxError at line {exc.lineno}, col {exc.offset}: {exc.msg}"
