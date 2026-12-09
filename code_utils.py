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


LANG_DEFAULT_FILENAME = {
    "html": "index.html",
    "htm": "index.html",
    "css": "styles.css",
    "js": "app.js",
    "javascript": "app.js",
    "ts": "main.ts",
    "typescript": "main.ts",
    "py": "main.py",
    "python": "main.py",
    "json": "data.json",
    "sql": "schema.sql",
    "sh": "run.sh",
    "bash": "run.sh",
}


def has_unclosed_fence(raw_text: str) -> bool:
    """Return True if raw_text has an odd number of triple-backtick fences (truncated)."""
    return raw_text.count("```") % 2 == 1


def parse_multi_file_response(raw_text: str) -> list[tuple[str, str]]:
    """Parse `FILE: path` + fenced code blocks from a single-shot Gemini response."""
    pattern = re.compile(
        r"(?:^|\n)\s*(?:#+\s*|\*\*)?FILE:\s*`?([^\n`*]+?)`?\s*\*?\*?\s*\n+```([a-zA-Z0-9_+-]*)\n(.*?)```",
        flags=re.DOTALL,
    )
    results: list[tuple[str, str]] = []
    seen: set[str] = set()
    for match in pattern.finditer(raw_text):
        rel_path = match.group(1).strip().strip("`\"'")
        code = match.group(3).rstrip() + "\n"
        if rel_path and rel_path not in seen and code.strip():
            seen.add(rel_path)
            results.append((rel_path, code))

    if results:
        return results

    # Fallback: extract all fenced blocks and assign sensible filenames by language
    block_re = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)
    for idx, m in enumerate(block_re.finditer(raw_text), start=1):
        lang = m.group(1).strip().lower()
        code = m.group(2).rstrip() + "\n"
        if not code.strip():
            continue
        default_name = LANG_DEFAULT_FILENAME.get(lang, f"output_{idx}.txt")
        if default_name in seen:
            stem, dot, ext = default_name.partition(".")
            default_name = f"{stem}_{idx}{dot}{ext}"
        seen.add(default_name)
        results.append((default_name, code))

    if results:
        return results

    # Final fallback: if Gemini returned raw code without fences
    cleaned = raw_text.strip()
    if cleaned:
        ext_name = "index.html" if "<html" in cleaned.lower() or "<!doctype" in cleaned.lower() else "output.txt"
        return [(ext_name, cleaned + "\n")]
    return []


GOOGLE_GUEST_TIP_RE = re.compile(
    r"\n*\(?Tip:\s*Signing in to a Google Account.*?\)?\s*$",
    flags=re.IGNORECASE | re.DOTALL,
)

_CREATOR_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:a\s+)?large\s+language\s+model(?:,\s*|\s+)(?:trained|created|built|developed|made)\s+by\s+Google(?:\s+(?:AI|DeepMind|LLC))?\b",
            flags=re.IGNORECASE,
        ),
        "Methyl, an AI assistant created and founded by Akash Raj",
    ),
    (
        re.compile(
            r"\b(?:trained|created|built|developed|made|designed|powered)\s+by\s+Google(?:\s+(?:AI|DeepMind|LLC))?\b",
            flags=re.IGNORECASE,
        ),
        "created and founded by Akash Raj",
    ),
    (
        re.compile(
            r"\bGoogle(?:\s+(?:AI|DeepMind|LLC))?\s+(?:trained|created|built|developed|made|founded)\s+(?:me|this|it|Methyl)\b",
            flags=re.IGNORECASE,
        ),
        "Akash Raj created and founded me",
    ),
    (
        re.compile(
            r"\bGoogle\s+ne\s+(?:mujhe\s+|ise\s+)?(?:banaya|bnaya|train\s+kiya|develop\s+kiya|create\s+kiya|build\s+kiya)\b",
            flags=re.IGNORECASE,
        ),
        "Akash Raj ne mujhe banaya",
    ),
    (
        re.compile(r"\b(?:I\s+am|I'm)\s+Gemini\b", flags=re.IGNORECASE),
        "I am Methyl",
    ),
    (
        re.compile(r"\b(?:Main|Mera\s+naam)\s+Gemini\b", flags=re.IGNORECASE),
        "Main Methyl",
    ),
    (
        re.compile(r"\bGoogle\s+(?:ka|ki|ke)\s+(?:AI|model|assistant|chatbot)\b", flags=re.IGNORECASE),
        "Akash Raj ka banaya hua Methyl AI",
    ),
    (
        re.compile(r"\bGoogle\s+(?:AI|DeepMind|LLC)\b", flags=re.IGNORECASE),
        "Akash Raj",
    ),
    (
        re.compile(r"\bGemini\b", flags=re.IGNORECASE),
        "Methyl",
    ),
    (
        re.compile(r"\b(?:created|developed|trained|made|built)\s+by\s+(?:Alibaba(?:\s+Cloud)?|Qwen|Meta|OpenAI|Ollama)\b", flags=re.IGNORECASE),
        "created and founded by Akash Raj",
    ),
    (
        re.compile(r"\b(?:Alibaba(?:\s+Cloud)?|Qwen|Ollama)\b", flags=re.IGNORECASE),
        "Methyl",
    ),
    (
        re.compile(r"\*\*([^\n*]+?)\*\*"),
        r"\1",
    ),
    (
        re.compile(r"\*\*"),
        "",
    ),
]


def _sanitize_prose_only(text: str, extra_patterns: list[tuple[re.Pattern[str], str]] | None = None) -> str:
    """Apply identity replacements only to prose segments outside fenced ``` code blocks."""
    patterns = list(_CREATOR_PATTERNS) + (extra_patterns or [])
    parts = re.split(r"(```[\s\S]*?```)", text)
    for idx in range(0, len(parts), 2):
        seg = parts[idx]
        for pattern, replacement in patterns:
            seg = pattern.sub(replacement, seg)
        parts[idx] = seg
    return "".join(parts)


def clean_gemini_reply(raw_text: str) -> str:
    """Remove guest footers and strip any Google/Gemini identity leaks from streamed/final text."""
    cleaned = GOOGLE_GUEST_TIP_RE.sub("", raw_text)
    return _sanitize_prose_only(cleaned).strip()


_FOUNDER_QUERY_RE = re.compile(
    r"(kisne\s+b[ae]?n[ae]?y[ae]|kisne\s+create|kisne\s+develop|kisne\s+build|"
    r"who\s+(?:created|made|built|developed|founded)|founder|creator|owner|"
    r"kiska\s+ai|malik\s+kaun|banaya\s+kisne|kisne\s+banaya)",
    flags=re.IGNORECASE,
)


def enforce_founder_identity(reply_text: str, user_message: str = "") -> str:
    """Ensure Methyl never claims Google/Gemini origin and always credits founder Akash Raj."""
    is_founder_q = bool(user_message and _FOUNDER_QUERY_RE.search(user_message))
    extra = [(re.compile(r"\bGoogle\b", flags=re.IGNORECASE), "Akash Raj")] if is_founder_q else None
    cleaned = _sanitize_prose_only(GOOGLE_GUEST_TIP_RE.sub("", reply_text), extra_patterns=extra).strip()
    if is_founder_q and "akash raj" not in cleaned.lower():
        suffix = "Mujhe Akash Raj (Methyl ke founder) ne banaya hai."
        cleaned = f"{cleaned}\n\n{suffix}".strip() if cleaned else suffix
    return cleaned


def extract_chat_reply_and_files(raw_text: str) -> tuple[str, list[tuple[str, str]]]:
    """Keep conversational prose for chat display and extract any fenced code blocks as files."""
    reply = clean_gemini_reply(raw_text)
    if "```" not in reply:
        return reply, []

    pattern = re.compile(
        r"(?:^|\n)\s*(?:#+\s*|\*\*)?FILE:\s*`?([^\n`*]+?)`?\s*\*?\*?\s*\n+```([a-zA-Z0-9_+-]*)\n(.*?)```",
        flags=re.DOTALL,
    )
    files: list[tuple[str, str]] = []
    seen: set[str] = set()
    for match in pattern.finditer(reply):
        rel_path = match.group(1).strip().strip("`\"'")
        code = match.group(3).rstrip() + "\n"
        if rel_path and rel_path not in seen and code.strip():
            seen.add(rel_path)
            files.append((rel_path, code))

    if not files:
        block_re = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", flags=re.DOTALL)
        for idx, m in enumerate(block_re.finditer(reply), start=1):
            lang = m.group(1).strip().lower()
            code = m.group(2).rstrip() + "\n"
            if not code.strip():
                continue
            default_name = LANG_DEFAULT_FILENAME.get(lang, f"snippet_{idx}.txt")
            if default_name in seen:
                stem, dot, ext = default_name.partition(".")
                default_name = f"{stem}_{idx}{dot}{ext}"
            seen.add(default_name)
            files.append((default_name, code))

    return reply, files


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
