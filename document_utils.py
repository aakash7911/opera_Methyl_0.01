"""Document & code file classification and text extraction utilities for Methyl."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff"}

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".xml",
    ".svg",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".env",
    ".sql",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".bat",
    ".log",
    ".java",
    ".kt",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".swift",
    ".r",
}

DOCUMENT_EXTENSIONS = IMAGE_EXTENSIONS | TEXT_EXTENSIONS | {".pdf", ".docx"}


def is_image_filename(filename: str) -> bool:
    return Path(filename).suffix.lower() in IMAGE_EXTENSIONS


def classify_attachment(filename: str) -> str:
    return "image" if is_image_filename(filename) else "document"


def guess_mime_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    mapping = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
        ".tiff": "image/tiff",
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".csv": "text/csv",
        ".json": "application/json",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".log": "text/plain",
        ".py": "text/x-python",
        ".js": "application/javascript",
        ".html": "text/html",
        ".css": "text/css",
        ".svg": "image/svg+xml",
    }
    return mapping.get(ext, "application/octet-stream")


def _clean_text(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf(file_path: Path, max_chars: int) -> tuple[str, int | None, str | None]:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        raw = file_path.read_bytes()
        # Lightweight fallback scan for literal text strings in uncompressed PDFs
        strings = re.findall(rb"\(([^()]{3,200})\)", raw)
        decoded = " ".join(s.decode("latin-1", errors="ignore") for s in strings[:400])
        note = "pypdf not installed; partial PDF text scan used."
        return _clean_text(decoded)[:max_chars], None, note

    reader = PdfReader(str(file_path))
    pages_out: list[str] = []
    total_len = 0
    page_count = len(reader.pages)
    for idx, page in enumerate(reader.pages, start=1):
        try:
            page_txt = (page.extract_text() or "").strip()
        except Exception:
            page_txt = ""
        if not page_txt:
            continue
        chunk = f"[Page {idx}]\n{page_txt}"
        if total_len + len(chunk) > max_chars:
            remaining = max(0, max_chars - total_len)
            if remaining > 40:
                pages_out.append(chunk[:remaining] + " ...")
            break
        pages_out.append(chunk)
        total_len += len(chunk) + 2

    note = None
    if not pages_out:
        note = "PDF appears to contain scanned images/no embedded text layer."
    return _clean_text("\n\n".join(pages_out)), page_count, note


def _extract_docx(file_path: Path, max_chars: int) -> tuple[str, str | None]:
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return "", "DOCX missing word/document.xml"
            xml_bytes = zf.read("word/document.xml")
    except Exception as exc:
        return "", f"Could not read DOCX archive: {exc}"

    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for elem in root.iter():
        if elem.tag.endswith("}p"):
            texts = [t.text for t in elem.iter() if t.tag.endswith("}t") and t.text]
            line = "".join(texts).strip()
            if line:
                paragraphs.append(line)
    joined = _clean_text("\n".join(paragraphs))
    return joined[:max_chars], None


def _extract_csv(raw_text: str, max_chars: int) -> tuple[str, str]:
    lines = raw_text.splitlines()
    row_count = len(lines)
    headers: list[str] = []
    try:
        reader = csv.reader(io.StringIO("\n".join(lines[:5])))
        headers = next(reader, [])
    except Exception:
        pass
    header_info = f"CSV ({row_count} lines, columns: {', '.join(headers[:12])})" if headers else f"CSV ({row_count} lines)"
    return raw_text[:max_chars], header_info


def extract_document_text(file_path: Path, max_chars: int = 12000) -> dict:
    """Extract clean readable text and summary metadata from a document or code file."""
    ext = file_path.suffix.lower()
    size_bytes = file_path.stat().st_size if file_path.exists() else 0
    page_count: int | None = None
    note: str | None = None
    text = ""
    extra_summary = ""

    if ext == ".pdf":
        text, page_count, note = _extract_pdf(file_path, max_chars=max_chars)
        kind = "pdf"
        extra_summary = f"PDF ({page_count} pages)" if page_count else "PDF"
    elif ext == ".docx":
        text, note = _extract_docx(file_path, max_chars=max_chars)
        kind = "docx"
        extra_summary = "Word Document (.docx)"
    else:
        raw_bytes = file_path.read_bytes()
        raw_text = raw_bytes[: max_chars * 4].decode("utf-8", errors="replace")
        raw_text = _clean_text(raw_text)
        if ext in (".csv", ".tsv"):
            text, extra_summary = _extract_csv(raw_text, max_chars=max_chars)
            kind = "csv"
        elif ext == ".json":
            kind = "json"
            try:
                parsed = json.loads(raw_text)
                pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
                text = pretty[:max_chars]
                if isinstance(parsed, dict):
                    extra_summary = f"JSON object (keys: {', '.join(list(parsed.keys())[:10])})"
                elif isinstance(parsed, list):
                    extra_summary = f"JSON array ({len(parsed)} items)"
                else:
                    extra_summary = "JSON value"
            except Exception:
                text = raw_text[:max_chars]
                extra_summary = "JSON text"
        else:
            kind = ext.lstrip(".") or "text"
            text = raw_text[:max_chars]
            line_count = len(text.splitlines())
            extra_summary = f"{kind.upper()} file ({line_count} lines)"

    truncated = len(text) >= max_chars
    kb = max(1, round(size_bytes / 1024))
    summary_parts = [f"{file_path.name}", f"{kb}KB"]
    if extra_summary:
        summary_parts.append(extra_summary)
    if note:
        summary_parts.append(note)

    return {
        "filename": file_path.name,
        "kind": kind,
        "size_bytes": size_bytes,
        "page_count": page_count,
        "char_count": len(text),
        "truncated": truncated,
        "note": note,
        "summary": " | ".join(summary_parts),
        "text": text,
    }
