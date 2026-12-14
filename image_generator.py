"""AI text-to-photo generator for Methyl with free HTTPS endpoint + Pillow studio fallback."""

from __future__ import annotations

import gc
import hashlib
from pathlib import Path
import random
import re
import ssl
import subprocess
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
    "bnana",
    "banana",
    "bna",
    "bana",
    "bnado",
    "banado",
    "bnadena",
    "banadena",
    "bna do",
    "bana do",
    "bna de",
    "bana de",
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
    "bhejo",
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


_HINGLISH_PHOTO_WORDS: dict[str, str] = {
    "ladka": "a young boy",
    "ldka": "a young boy",
    "ladki": "a young girl",
    "ldki": "a young girl",
    "baccha": "a child",
    "bacha": "a child",
    "aadmi": "a man",
    "admi": "a man",
    "aurat": "a woman",
    "dost": "friend",
    "log": "people",
    "betha": "sitting",
    "baitha": "sitting",
    "bethi": "sitting",
    "baithi": "sitting",
    "bethe": "sitting",
    "baithe": "sitting",
    "khada": "standing",
    "khadi": "standing",
    "chal": "walking",
    "daud": "running",
    "sota": "sleeping",
    "soya": "sleeping",
    "muskurata": "smiling",
    "has": "smiling",
    "udta": "flying",
    "ped": "tree",
    "paed": "tree",
    "branch": "tree branch",
    "daali": "tree branch",
    "dali": "tree branch",
    "tahni": "tree branch",
    "patte": "leaves",
    "phool": "flowers",
    "bagicha": "garden",
    "park": "lush park",
    "jungle": "forest",
    "jangal": "forest",
    "pahad": "mountains",
    "nadi": "river",
    "samundar": "ocean",
    "pani": "water",
    "paani": "water",
    "barish": "rain",
    "baarish": "rain",
    "asman": "sky",
    "aasmaan": "sky",
    "badal": "clouds",
    "chand": "full moon",
    "suraj": "sun",
    "taare": "stars",
    "sitare": "stars",
    "raat": "night",
    "subah": "sunrise morning",
    "shaam": "sunset evening",
    "din": "daylight",
    "shehar": "city",
    "shahar": "city",
    "ghar": "house",
    "mahal": "palace",
    "mandir": "temple",
    "sadak": "street",
    "pul": "bridge",
    "gaadi": "car",
    "car": "car",
    "bike": "motorcycle",
    "kutta": "dog",
    "billi": "cat",
    "sher": "lion",
    "ghoda": "horse",
    "pakshi": "bird",
    "chidiya": "bird",
    "titli": "butterfly",
    "rang": "colorful",
    "neela": "blue",
    "laal": "red",
    "hara": "green",
    "peela": "yellow",
    "kala": "black",
    "safed": "white",
    "gulabi": "pink",
    "chamakta": "glowing",
    "sunder": "beautiful",
    "sundar": "beautiful",
    "khubsurat": "beautiful",
    "jisme": "with",
    "jiisme": "with",
    "jaha": "where",
    "jahan": "where",
    "usme": "with",
    "uper": "on top of",
    "upar": "on top of",
    "neeche": "under",
    "niche": "under",
    "paas": "near",
    "bahar": "outside",
    "andar": "inside",
    "saath": "with",
    "sath": "with",
    "aur": "and",
    "orr": "and",
    "or": "and",
    "pr": "on",
    "par": "on",
    "pe": "on",
    "me": "in",
    "mein": "in",
    "ke": "",
    "ki": "",
    "ka": "",
    "ko": "",
    "se": "from",
    "ek": "",
    "ak": "",
    "mere": "",
    "liye": "",
    "ho": "",
    "hio": "",
    "hai": "",
    "hua": "",
    "hui": "",
    "banao": "",
    "bnao": "",
    "bnana": "",
    "banana": "",
    "bnado": "",
    "banado": "",
    "bnadena": "",
    "banadena": "",
    "bnake": "",
    "banakar": "",
    "bana": "",
    "bna": "",
    "chahiye": "",
    "nikalo": "",
    "dikhao": "",
    "dikhado": "",
    "photo": "",
    "phto": "",
    "phtot": "",
    "phtotsh": "",
    "pic": "",
    "picture": "",
    "image": "",
    "img": "",
    "tasveer": "",
    "tasvir": "",
}


def _clean_prompt_for_image_api(prompt_text: str) -> str:
    txt = re.sub(r"https?://\S+", "", prompt_text).strip()
    tokens = re.findall(r"[a-zA-Z0-9]+|[^\w\s]", txt)
    out_words: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in _HINGLISH_PHOTO_WORDS:
            mapped = _HINGLISH_PHOTO_WORDS[low]
            if mapped:
                out_words.append(mapped)
        elif re.match(r"^[a-zA-Z0-9]+$", tok):
            out_words.append(tok)
    cleaned = re.sub(r"\s+", " ", " ".join(out_words)).strip(" ,.-")
    cleaned = re.sub(
        r"\b(tree branch|tree|lush park|park|garden|chair|bench|roof|ground|grass|rock|car|motorcycle|house)\s+(on|in|near|under)\s+(sitting|standing|sleeping|walking|running)\b",
        r"\3 \2 a \1",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"^(with|and|on|in|of|from)\s+", "", cleaned, flags=re.IGNORECASE).strip(" ,.-")
    if len(cleaned) < 4:
        cleaned = re.sub(r"\s+", " ", txt).strip()
    if cleaned and "detailed" not in cleaned.lower():
        cleaned = f"{cleaned}, cinematic lighting, highly detailed digital art"
    if len(cleaned) > 360:
        cleaned = cleaned[:360]
    return cleaned or "vibrant cosmic neon digital artwork"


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
    """Fetch a real AI-generated image from Pollinations (Flux first so free tier doesn't 402)."""
    from PIL import Image  # type: ignore
    import io

    clean = _clean_prompt_for_image_api(prompt_text)
    encoded = urllib.parse.quote(clean, safe="")
    seed = random.randint(1, 999999)
    urls = [
        f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&model=flux&nologo=true&seed={seed}",
        f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&model=turbo&nologo=true&seed={seed + 1}",
        f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true&seed={seed + 2}",
    ]
    ssl_ctx = None
    try:
        import certifi  # type: ignore
        ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ssl_ctx = ssl.create_default_context()

    for url in urls:
        data: bytes | None = None
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; MethylAI/1.0)", "Accept": "image/*"},
            )
            with urllib.request.urlopen(req, timeout=40, context=ssl_ctx) as resp:
                ctype = (resp.headers.get("content-type") or "").lower()
                if "text/html" not in ctype:
                    data = resp.read()
        except Exception:
            try:
                proc = subprocess.run(
                    ["curl", "-fSL", "--max-time", "40", url],
                    capture_output=True,
                    check=True,
                )
                data = proc.stdout
            except Exception:
                data = None

        if not data or len(data) < 2048:
            continue
        try:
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
            if im.height >= 400:
                cropped = im.crop((0, 0, im.width, im.height - 44))
                save_fmt = "JPEG" if ext == "jpg" else ("WEBP" if ext == "webp" else "PNG")
                cropped.save(out_path, format=save_fmt, quality=92)
                cropped.close()
            else:
                out_path.write_bytes(raw_bytes)
        gc.collect()
        return out_path, "ai_generated"

    out_path = _next_generated_path(dst_dir, filename_hint, ext="png")
    _render_studio_fallback_png(prompt_text, out_path, width=width, height=height)
    return out_path, "studio_render"
