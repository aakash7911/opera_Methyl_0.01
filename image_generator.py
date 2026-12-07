"""AI text-to-photo generator for Methyl with free HTTPS endpoint + Pillow studio fallback."""

from __future__ import annotations

import gc
import hashlib
from pathlib import Path
import random
import re
import textwrap
import urllib.parse
import urllib.request


_PHOTO_NOUNS = (
    "photo",
    "phto",
    "phtot",
    "phtotsh",
    "photos",
    "image",
    "img",
    "pic",
    "picture",
    "tasveer",
    "tasvir",
    "wallpaper",
    "poster",
    "logo",
    "avatar",
    "dp",
    "thumbnail",
    "illustration",
    "drawing",
    "art",
    "painting",
    "portrait",
    "banner",
)

_ACTION_WORDS = (
    "bnao",
    "banao",
    "bnake",
    "bna ke",
    "bana ke",
    "banakar",
    "create",
    "generate",
    "make",
    "draw",
    "design",
    "render",
    "nikalo",
    "chahiye",
    "do",
    "dikh",
)

_CODE_EXCLUSIONS = (
    "html",
    "css",
    "javascript",
    "react",
    "python",
    "webpage",
    "website",
    "login page",
    "dashboard",
    "script",
    "app ",
    "backend",
    "api ",
    "code ",
)


def _contains_any_word(text: str, words: tuple[str, ...]) -> bool:
    for w in words:
        pattern = r"\b" + re.escape(w.strip()) + r"\b"
        if re.search(pattern, text):
            return True
    return False


def detect_image_generation_intent(
    user_message: str,
    has_attached_image: bool = False,
    attached_this_turn: bool = False,
) -> bool:
    """Return True when the user wants Methyl to create/generate a new photo from text."""
    low = (user_message or "").strip().lower()
    if not low:
        return False

    ref_existing = any(
        k in low
        for k in ("is photo", "ye photo", "this photo", "this image", "is pic", "isko", "isme", "edit", "pichli photo")
    )
    if (attached_this_turn or has_attached_image) and ref_existing:
        return False

    # If user attached a photo this turn alongside an edit command, treat as editing unless they clearly ask for a new one
    if attached_this_turn and not any(k in low for k in ("new photo", "nayi photo", "another photo")):
        return False

    if not _contains_any_word(low, _PHOTO_NOUNS):
        return False

    # Avoid hijacking HTML/code generation requests like "ek photo gallery website banao"
    if _contains_any_word(low, tuple(w.strip() for w in _CODE_EXCLUSIONS)):
        return False

    return _contains_any_word(low, _ACTION_WORDS)


def extract_image_generate_blocks(raw_text: str) -> tuple[str, list[str]]:
    """Extract `IMAGE_GENERATE: <prompt>` directives emitted by Gemini and strip tags from reply text."""
    prompts: list[str] = []
    pattern = re.compile(r"^\s*IMAGE_GENERATE:\s*(.+?)\s*$", flags=re.IGNORECASE | re.MULTILINE)

    def _collect(match: re.Match[str]) -> str:
        val = match.group(1).strip().strip("`\"'")
        if val:
            prompts.append(val)
        return ""

    cleaned = pattern.sub(_collect, raw_text).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, prompts


def _clean_prompt_for_image_api(prompt_text: str) -> str:
    txt = re.sub(r"https?://\S+", "", prompt_text).strip()
    if len(txt) > 360:
        txt = txt[:360]
    return txt or "vibrant cosmic neon digital artwork"


def _next_generated_path(dst_dir: Path, stem: str, ext: str = "png") -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_")[:40] or "methyl_photo"
    candidate = dst_dir / f"{safe_stem}.{ext}"
    idx = 2
    while candidate.exists():
        candidate = dst_dir / f"{safe_stem}_{idx}.{ext}"
        idx += 1
    return candidate


def _try_pollinations_download(prompt_text: str, width: int = 768, height: int = 768) -> bytes | None:
    """Fetch a real AI-generated image from Pollinations (free, no API key required)."""
    from PIL import Image  # type: ignore
    import io

    clean = _clean_prompt_for_image_api(prompt_text)
    encoded = urllib.parse.quote(clean, safe="")
    seed = random.randint(1, 999999)
    urls = [
        f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true&seed={seed}",
        f"https://pollinations.ai/p/{encoded}?width={width}&height={height}&nologo=true&seed={seed}",
    ]
    for url in urls:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Methyl-AI-Studio/1.0", "Accept": "image/*"},
            )
            with urllib.request.urlopen(req, timeout=28) as resp:
                data = resp.read()
            if len(data) < 1024:
                continue
            with Image.open(io.BytesIO(data)) as im:
                im.verify()
            return data
        except Exception:
            continue
    return None


def _render_studio_fallback_png(prompt_text: str, dst_path: Path, width: int = 768, height: int = 768) -> None:
    """Generate a vibrant cosmic artwork PNG locally via Pillow if remote AI image API is unreachable."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont  # type: ignore

    digest = hashlib.sha256(prompt_text.encode("utf-8", errors="ignore")).digest()
    bg_a = (12 + digest[0] % 28, 6 + digest[1] % 18, 34 + digest[2] % 48)
    acc_1 = (56 + digest[3] % 80, 140 + digest[4] % 95, 220 + digest[5] % 35)
    acc_2 = (160 + digest[6] % 80, 55 + digest[7] % 80, 210 + digest[8] % 45)
    acc_3 = (220 + digest[9] % 35, 70 + digest[10] % 80, 140 + digest[11] % 90)

    img = Image.new("RGB", (width, height), bg_a)
    draw = ImageDraw.Draw(img)

    # Diagonal soft cosmic gradient bands
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(bg_a[0] * (1 - t) + (acc_2[0] // 4) * t)
        g = int(bg_a[1] * (1 - t) + (acc_1[1] // 5) * t)
        b = int(bg_a[2] * (1 - t) + (acc_2[2] // 3) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Glowing orbs
    overlay = Image.new("RGB", (width, height), (0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    cx1, cy1 = int(width * (0.25 + (digest[12] % 30) / 100)), int(height * (0.28 + (digest[13] % 25) / 100))
    cx2, cy2 = int(width * (0.68 + (digest[14] % 20) / 100)), int(height * (0.65 + (digest[15] % 20) / 100))
    odraw.ellipse((cx1 - 190, cy1 - 190, cx1 + 190, cy1 + 190), fill=acc_1)
    odraw.ellipse((cx2 - 210, cy2 - 210, cx2 + 210, cy2 + 210), fill=acc_3)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=65))
    img = Image.blend(img, overlay, alpha=0.45)
    overlay.close()

    # Crisp glass card + prompt caption
    draw = ImageDraw.Draw(img)
    pad = 54
    draw.rounded_rectangle(
        (pad, height // 2 - 135, width - pad, height // 2 + 135),
        radius=28,
        fill=(14, 9, 32),
        outline=acc_2,
        width=3,
    )

    try:
        title_font = ImageFont.load_default(size=32)
        body_font = ImageFont.load_default(size=24)
    except TypeError:
        title_font = ImageFont.load_default()
        body_font = ImageFont.load_default()

    draw.text((pad + 32, height // 2 - 102), "METHYL AI STUDIO", font=title_font, fill=acc_1)
    wrapped = textwrap.wrap(prompt_text.strip()[:140] or "Custom Artwork", width=34)[:4]
    y_cursor = height // 2 - 42
    for line in wrapped:
        draw.text((pad + 32, y_cursor), line, font=body_font, fill=(241, 245, 249))
        y_cursor += 34

    img.save(dst_path, format="PNG", optimize=True)
    img.close()
    gc.collect()


def generate_photo_file(
    prompt_text: str,
    dst_dir: Path,
    filename_hint: str = "methyl_photo",
    width: int = 768,
    height: int = 768,
) -> tuple[Path, str]:
    """Generate a real PNG/JPG image for `prompt_text` inside `dst_dir` and return `(path, source_label)`."""
    raw_bytes = _try_pollinations_download(prompt_text, width=width, height=height)
    if raw_bytes is not None:
        from PIL import Image  # type: ignore
        import io

        with Image.open(io.BytesIO(raw_bytes)) as im:
            fmt = (im.format or "PNG").lower()
            ext = "jpg" if fmt == "jpeg" else ("webp" if fmt == "webp" else "png")
            out_path = _next_generated_path(dst_dir, filename_hint, ext=ext)
            out_path.write_bytes(raw_bytes)
        gc.collect()
        return out_path, "ai_generated"

    out_path = _next_generated_path(dst_dir, filename_hint, ext="png")
    _render_studio_fallback_png(prompt_text, out_path, width=width, height=height)
    return out_path, "studio_render"
