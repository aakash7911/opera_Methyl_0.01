"""Lightweight local image inspection and Pillow-powered photo editor for Methyl."""

from __future__ import annotations

import gc
import json
from pathlib import Path
import re
import shutil
import subprocess


def _extract_ocr_text(image_path: Path, max_chars: int = 3000) -> str:
    """Extract readable text from screenshots/photos using tesseract-ocr when installed."""
    tess = shutil.which("tesseract")
    if not tess:
        return ""
    try:
        proc = subprocess.run(
            [tess, str(image_path), "stdout", "--psm", "3"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        if proc.returncode != 0:
            return ""
        txt = re.sub(r"\n{3,}", "\n\n", proc.stdout or "").strip()
        return txt[:max_chars]
    except Exception:
        return ""


def inspect_image(image_path: Path, include_ocr: bool = False) -> dict:
    """Inspect an image cleanly with minimal RAM usage and summarize colors, size, and EXIF."""
    size_bytes = image_path.stat().st_size if image_path.exists() else 0
    kb = max(1, round(size_bytes / 1024))

    try:
        from PIL import ExifTags, Image  # type: ignore
    except ImportError:
        return {
            "filename": image_path.name,
            "size_bytes": size_bytes,
            "width": None,
            "height": None,
            "format": image_path.suffix.lstrip(".").upper() or "IMAGE",
            "mode": None,
            "dominant_colors": [],
            "brightness_label": "unknown",
            "summary": f"{image_path.name} ({kb}KB image)",
        }

    dominant_colors: list[str] = []
    brightness_label = "balanced"
    exif_summary = ""
    width = height = 0
    fmt = image_path.suffix.lstrip(".").upper() or "IMAGE"
    mode = ""

    with Image.open(image_path) as img:
        width, height = img.size
        fmt = img.format or fmt
        mode = img.mode

        # Tiny thumbnail for fast, near-zero RAM color/brightness profiling
        thumb = img.convert("RGB")
        thumb.thumbnail((48, 48))
        pixels = list(thumb.getdata())
        if pixels:
            avg_luma = sum((0.299 * r + 0.587 * g + 0.114 * b) for r, g, b in pixels) / len(pixels)
            if avg_luma < 80:
                brightness_label = "dark"
            elif avg_luma > 180:
                brightness_label = "bright"
            else:
                brightness_label = "balanced"

            quant = thumb.quantize(colors=4).convert("RGB")
            palette_counts = quant.getcolors(maxcolors=256) or []
            palette_counts.sort(key=lambda item: item[0], reverse=True)
            for _count, (r, g, b) in palette_counts[:4]:
                dominant_colors.append(f"#{r:02x}{g:02x}{b:02x}")
        thumb.close()

        try:
            raw_exif = img.getexif()
            if raw_exif:
                wanted = {}
                for k, v in raw_exif.items():
                    tag_name = ExifTags.TAGS.get(k, str(k))
                    if tag_name in ("Make", "Model", "DateTimeOriginal", "DateTime") and v:
                        wanted[tag_name] = str(v).strip()
                if wanted:
                    exif_summary = ", ".join(f"{k}: {v}" for k, v in wanted.items())
        except Exception:
            pass

    gc.collect()
    orient = "landscape" if width > height else ("portrait" if height > width else "square")
    colors_str = ", ".join(dominant_colors) if dominant_colors else "n/a"
    parts = [
        f"{image_path.name}",
        f"{width}x{height} ({orient})",
        f"{fmt}/{mode}",
        f"{kb}KB",
        f"tone: {brightness_label}",
        f"colors: {colors_str}",
    ]
    if exif_summary:
        parts.append(f"EXIF: {exif_summary}")

    ocr_text = _extract_ocr_text(image_path) if include_ocr else ""
    return {
        "filename": image_path.name,
        "size_bytes": size_bytes,
        "width": width,
        "height": height,
        "format": fmt,
        "mode": mode,
        "dominant_colors": dominant_colors,
        "brightness_label": brightness_label,
        "ocr_text": ocr_text,
        "summary": " | ".join(parts),
    }


def extract_image_edit_blocks(raw_text: str) -> tuple[str, list[tuple[str, dict]]]:
    """Extract `IMAGE_EDIT: filename` + nested JSON blocks from Gemini response and return clean prose."""
    edits: list[tuple[str, dict]] = []
    decoder = json.JSONDecoder()
    marker_re = re.compile(r"IMAGE_EDIT:\s*([^\r\n]+)", flags=re.IGNORECASE)

    spans_to_remove: list[tuple[int, int]] = []
    pos = 0
    while True:
        match = marker_re.search(raw_text, pos)
        if not match:
            break
        target_name = match.group(1).strip().strip("`\"'")
        brace_idx = raw_text.find("{", match.end())
        if brace_idx == -1 or brace_idx - match.end() > 40:
            pos = match.end()
            continue
        try:
            ops, json_end = decoder.raw_decode(raw_text, brace_idx)
        except Exception:
            pos = match.end()
            continue

        if isinstance(ops, dict):
            edits.append((target_name, ops))
        remove_end = json_end
        fence_tail = re.match(r"[ \t]*(?:\r?\n)?[ \t]*```", raw_text[json_end:])
        if fence_tail:
            remove_end += fence_tail.end()
        spans_to_remove.append((match.start(), remove_end))
        pos = remove_end

    if not spans_to_remove:
        return raw_text.strip(), edits

    parts: list[str] = []
    last = 0
    for start, end in spans_to_remove:
        parts.append(raw_text[last:start])
        last = end
    parts.append(raw_text[last:])
    cleaned = "".join(parts).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, edits


def parse_direct_edit_ops(user_message: str) -> dict | None:
    """Parse common Hinglish/Hindi/English photo edit commands deterministically as fallback."""
    msg = (user_message or "").strip()
    low = msg.lower()
    ops: dict = {}

    edit_intent_keywords = (
        "edit",
        "blur",
        "dhundhla",
        "bright",
        "brightness",
        "roshni",
        "contrast",
        "saturat",
        "vibrant",
        "color",
        "colour",
        "black and white",
        "black & white",
        "b&w",
        "grayscale",
        "greyscale",
        "sepia",
        "vintage",
        "retro",
        "invert",
        "negative",
        "sharpen",
        "sharp",
        "clear",
        "enhance",
        "hd",
        "crop",
        "square",
        "resize",
        "rotate",
        "ghuma",
        "flip",
        "mirror",
        "ult",
        "border",
        "frame",
        "vignette",
        "sketch",
        "pencil",
        "emboss",
        "warm",
        "cool",
        "circle",
        "round",
        "avatar",
        "dp",
        "text",
        "likho",
        "caption",
        "watermark",
        "compress",
        "webp",
        "jpg",
        "jpeg",
        "png",
        "thumbnail",
        "neon",
        "glow",
        "filter",
        "cartoon",
        "painting",
        "accha",
        "sundar",
        "banao",
        "bnao",
        "style",
        "effect",
    )
    if not any(kw in low for kw in edit_intent_keywords):
        return None

    # Ignore pure coding/question prompts that only mention "color" or "image" casually unless action words exist
    if any(k in low for k in ("black and white", "black & white", "b&w", "grayscale", "greyscale")):
        ops["grayscale"] = True
    if any(k in low for k in ("sepia", "vintage", "retro")):
        ops["sepia"] = True
    if any(k in low for k in ("invert", "negative")):
        ops["invert"] = True
    if any(k in low for k in ("sketch", "pencil")):
        ops["sketch"] = True
    if "cartoon" in low:
        ops["cartoon"] = True
    if "painting" in low:
        ops["painting"] = True
    if "emboss" in low:
        ops["emboss"] = True
    if "warm" in low:
        ops["warmth"] = 0.18
    elif "cool" in low or "blue tint" in low:
        ops["warmth"] = -0.18

    if "background blur" in low or "portrait" in low or "bokeh" in low:
        ops["background_blur"] = 8.0
    elif "blur" in low or "dhundhla" in low:
        m = re.search(r"blur\s*(?:by|radius|=)?\s*(\d+(?:\.\d+)?)", low)
        ops["blur"] = float(m.group(1)) if m else 4.5

    if any(k in low for k in ("sharpen", "sharp", "clear", "hd", "enhance")):
        ops["sharpen"] = 1.65
        if "enhance" in low or "hd" in low:
            ops.setdefault("contrast", 1.15)
            ops.setdefault("saturation", 1.15)

    if any(k in low for k in ("bright", "brightness", "roshni", "light")):
        if any(k in low for k in ("kam", "low", "dark", "dim", "reduce", "decrease", "ghat")):
            ops["brightness"] = 0.78
        else:
            ops["brightness"] = 1.24

    if "contrast" in low:
        if any(k in low for k in ("kam", "low", "reduce", "decrease")):
            ops["contrast"] = 0.82
        else:
            ops["contrast"] = 1.25

    if any(k in low for k in ("vibrant", "saturat", "colorful", "colourful")):
        ops["saturation"] = 1.38

    if "vignette" in low:
        ops["vignette"] = 0.45

    if any(k in low for k in ("neon", "glow", "border", "frame")):
        color = "#a855f7" if "neon" in low or "purple" in low else ("#ec4899" if "pink" in low else "#38bdf8")
        if "white" in low or "safed" in low:
            color = "#ffffff"
        elif "black" in low:
            color = "#09090b"
        elif "gold" in low or "yellow" in low:
            color = "#facc15"
        ops["border"] = {"size": 18, "color": color}

    if any(k in low for k in ("circle", "round", "avatar", "dp")):
        ops["circle_crop"] = True

    # Rotation
    rot_match = re.search(r"rotate\s*(?:by)?\s*(-?\d+)", low)
    if rot_match:
        ops["rotate"] = int(rot_match.group(1))
    elif "rotate" in low or "ghuma" in low:
        ops["rotate"] = 90

    if "flip" in low or "mirror" in low:
        if "vertical" in low:
            ops["flip_vertical"] = True
        else:
            ops["flip_horizontal"] = True

    # Aspect / crop
    if "16:9" in low or "youtube" in low or "thumbnail" in low:
        ops["aspect_crop"] = "16:9"
    elif "9:16" in low or "reel" in low or "short" in low or "story" in low:
        ops["aspect_crop"] = "9:16"
    elif "4:5" in low:
        ops["aspect_crop"] = "4:5"
    elif "square" in low or "1:1" in low or "crop" in low:
        ops.setdefault("aspect_crop", "1:1")

    # Explicit resize e.g. 800x600 or 1080x1080
    dim_match = re.search(r"(\d{2,4})\s*[x×]\s*(\d{2,4})", low)
    if dim_match:
        ops["resize"] = [int(dim_match.group(1)), int(dim_match.group(2))]

    # Text overlay inside quotes e.g. text "Hello World" or likho 'Methyl'
    text_match = re.search(r'(?:text|likho|caption|watermark|title)\s*[:=-]?\s*["\']([^"\']{1,80})["\']', msg, flags=re.I)
    if not text_match:
        text_match = re.search(r'["\']([^"\']{2,60})["\']', msg) if any(k in low for k in ("text", "likho", "caption", "watermark")) else None
    if text_match:
        ops["text_overlay"] = {
            "text": text_match.group(1).strip(),
            "position": "top" if "top" in low or "upar" in low else ("center" if "center" in low or "beech" in low else "bottom"),
            "color": "#ffffff",
        }

    if "webp" in low:
        ops["output_format"] = "webp"
    elif "jpg" in low or "jpeg" in low:
        ops["output_format"] = "jpg"
    elif "compress" in low:
        ops["output_format"] = "jpg"
        ops["quality"] = 72

    if not ops:
        ops = {"contrast": 1.15, "saturation": 1.18, "sharpen": 1.25}
    return ops


def _clamp_factor(value: object, default: float = 1.0, lo: float = 0.1, hi: float = 3.0) -> float:
    try:
        num = float(value)  # type: ignore[arg-type]
    except Exception:
        return default
    return max(lo, min(hi, num))


def apply_image_edits(src_path: Path, dst_dir: Path, ops: dict) -> tuple[Path, list[str]]:
    """Apply real pixel-level edits to `src_path` with Pillow and save the edited file into `dst_dir`."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps  # type: ignore

    dst_dir.mkdir(parents=True, exist_ok=True)
    applied: list[str] = []

    with Image.open(src_path) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        has_alpha = img.mode in ("RGBA", "LA")
        img = img.convert("RGBA" if has_alpha else "RGB")

    # Guard Render 512MB RAM on huge camera images
    max_edge = 2200
    if max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

    # Geometry: rotate / flip
    rotate_deg = ops.get("rotate")
    if rotate_deg:
        deg = float(rotate_deg)
        img = img.rotate(-deg, expand=True)
        applied.append(f"rotated {deg:g}°")

    if ops.get("flip_horizontal"):
        img = ImageOps.mirror(img)
        applied.append("flipped horizontally")

    if ops.get("flip_vertical"):
        img = ImageOps.flip(img)
        applied.append("flipped vertically")

    # Crop (explicit box [left, top, right, bottom] fractions 0..1 or pixels, or aspect_crop)
    crop_box = ops.get("crop")
    if isinstance(crop_box, (list, tuple)) and len(crop_box) == 4:
        w, h = img.size
        vals = [float(v) for v in crop_box]
        if all(0.0 <= v <= 1.0 for v in vals):
            box = (int(vals[0] * w), int(vals[1] * h), int(vals[2] * w), int(vals[3] * h))
        else:
            box = (max(0, int(vals[0])), max(0, int(vals[1])), min(w, int(vals[2])), min(h, int(vals[3])))
        if box[2] > box[0] + 4 and box[3] > box[1] + 4:
            img = img.crop(box)
            applied.append("cropped region")

    aspect = str(ops.get("aspect_crop") or "").strip()
    if aspect in ("1:1", "16:9", "9:16", "4:5"):
        tw, th = map(int, aspect.split(":"))
        w, h = img.size
        target_ratio = tw / th
        curr_ratio = w / max(1, h)
        if curr_ratio > target_ratio:
            new_w = max(4, int(h * target_ratio))
            left = (w - new_w) // 2
            img = img.crop((left, 0, left + new_w, h))
        elif curr_ratio < target_ratio:
            new_h = max(4, int(w / target_ratio))
            top = (h - new_h) // 2
            img = img.crop((0, top, w, top + new_h))
        applied.append(f"cropped to {aspect}")

    # Resize
    resize_val = ops.get("resize")
    if isinstance(resize_val, (list, tuple)) and len(resize_val) == 2:
        rw = max(16, min(3000, int(resize_val[0])))
        rh = max(16, min(3000, int(resize_val[1])))
        img = img.resize((rw, rh), Image.Resampling.LANCZOS)
        applied.append(f"resized to {rw}x{rh}")

    # Tone & Color adjustments (split alpha cleanly if RGBA)
    alpha_band = img.split()[3] if img.mode == "RGBA" else None
    rgb = img.convert("RGB")

    brightness = _clamp_factor(ops.get("brightness"), 1.0, 0.2, 2.5)
    if abs(brightness - 1.0) > 0.02:
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
        applied.append(f"brightness {brightness:.2f}x")

    contrast = _clamp_factor(ops.get("contrast"), 1.0, 0.2, 2.5)
    if abs(contrast - 1.0) > 0.02:
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
        applied.append(f"contrast {contrast:.2f}x")

    saturation = _clamp_factor(ops.get("saturation"), 1.0, 0.0, 2.5)
    if abs(saturation - 1.0) > 0.02:
        rgb = ImageEnhance.Color(rgb).enhance(saturation)
        applied.append(f"saturation {saturation:.2f}x")

    sharpen = _clamp_factor(ops.get("sharpen"), 1.0, 0.0, 3.0)
    if abs(sharpen - 1.0) > 0.02:
        rgb = ImageEnhance.Sharpness(rgb).enhance(sharpen)
        applied.append(f"sharpen {sharpen:.2f}x")

    warmth = float(ops.get("warmth") or 0.0)
    if abs(warmth) > 0.02:
        r_ch, g_ch, b_ch = rgb.split()
        shift = max(-45, min(45, int(warmth * 120)))
        r_ch = r_ch.point(lambda p: max(0, min(255, p + shift)))
        b_ch = b_ch.point(lambda p: max(0, min(255, p - shift)))
        rgb = Image.merge("RGB", (r_ch, g_ch, b_ch))
        applied.append("warm tone" if shift > 0 else "cool tone")

    if ops.get("grayscale"):
        rgb = ImageOps.grayscale(rgb).convert("RGB")
        applied.append("black & white")

    if ops.get("sepia"):
        gray = ImageOps.grayscale(rgb)
        rgb = ImageOps.colorize(gray, black="#24160e", white="#f5deb3")
        applied.append("sepia tone")

    if ops.get("invert"):
        rgb = ImageOps.invert(rgb)
        applied.append("color inverted")

    if ops.get("sketch"):
        rgb = ImageOps.grayscale(rgb).filter(ImageFilter.CONTOUR).convert("RGB")
        applied.append("pencil sketch")

    if ops.get("cartoon"):
        rgb = ImageOps.posterize(rgb.filter(ImageFilter.SMOOTH_MORE), 4)
        rgb = ImageEnhance.Color(rgb).enhance(1.35)
        applied.append("cartoon style")

    if ops.get("painting"):
        rgb = rgb.filter(ImageFilter.SMOOTH_MORE).filter(ImageFilter.EDGE_ENHANCE)
        rgb = ImageEnhance.Color(rgb).enhance(1.25)
        applied.append("painting effect")

    if ops.get("emboss"):
        rgb = rgb.filter(ImageFilter.EMBOSS)
        applied.append("emboss filter")

    blur_val = float(ops.get("blur") or 0.0)
    if blur_val > 0.1:
        radius = max(0.5, min(25.0, blur_val))
        rgb = rgb.filter(ImageFilter.GaussianBlur(radius=radius))
        applied.append(f"blur {radius:.1f}px")

    bg_blur = ops.get("background_blur")
    if bg_blur:
        radius = float(bg_blur) if not isinstance(bg_blur, bool) else 8.0
        radius = max(2.0, min(20.0, radius))
        w, h = rgb.size
        blurred = rgb.filter(ImageFilter.GaussianBlur(radius=radius))
        mask = Image.new("L", (w, h), 0)
        draw_m = ImageDraw.Draw(mask)
        pad_x, pad_y = int(w * 0.16), int(h * 0.14)
        draw_m.ellipse((pad_x, pad_y, w - pad_x, h - pad_y), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=max(12, min(w, h) // 10)))
        rgb = Image.composite(rgb, blurred, mask)
        blurred.close()
        mask.close()
        applied.append("portrait background blur")

    vignette_strength = float(ops.get("vignette") or 0.0)
    if vignette_strength > 0.05:
        w, h = rgb.size
        strength = max(0.1, min(0.85, vignette_strength))
        dark = Image.new("RGB", (w, h), (10, 5, 22))
        mask = Image.new("L", (w, h), int(255 * (1.0 - strength)))
        draw_v = ImageDraw.Draw(mask)
        draw_v.ellipse((int(w * 0.08), int(h * 0.08), int(w * 0.92), int(h * 0.92)), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=max(16, min(w, h) // 8)))
        rgb = Image.composite(rgb, dark, mask)
        dark.close()
        mask.close()
        applied.append("vignette")

    if alpha_band is not None:
        img = rgb.convert("RGBA")
        img.putalpha(alpha_band)
    else:
        img = rgb

    # Circular avatar mask
    if ops.get("circle_crop"):
        w, h = img.size
        side = min(w, h)
        left, top = (w - side) // 2, (h - side) // 2
        img = img.crop((left, top, left + side, top + side)).convert("RGBA")
        circle_mask = Image.new("L", (side, side), 0)
        ImageDraw.Draw(circle_mask).ellipse((0, 0, side - 1, side - 1), fill=255)
        img.putalpha(circle_mask)
        circle_mask.close()
        applied.append("circular avatar crop")

    # Border / frame
    border_cfg = ops.get("border")
    if isinstance(border_cfg, dict) and int(border_cfg.get("size") or 0) > 0:
        bsize = max(2, min(120, int(border_cfg.get("size", 12))))
        bcolor = str(border_cfg.get("color") or "#8b5cf6")
        img = ImageOps.expand(img, border=bsize, fill=bcolor)
        applied.append(f"{bsize}px frame ({bcolor})")

    # Text overlay / watermark
    text_cfg = ops.get("text_overlay")
    if isinstance(text_cfg, dict) and str(text_cfg.get("text") or "").strip():
        label = str(text_cfg["text"]).strip()[:80]
        pos = str(text_cfg.get("position") or "bottom").lower()
        tcolor = str(text_cfg.get("color") or "#ffffff")
        w, h = img.size
        font_size = int(text_cfg.get("size") or max(20, min(72, w // 14)))
        try:
            font = ImageFont.load_default(size=font_size)
        except TypeError:
            font = ImageFont.load_default()
        draw = ImageDraw.Draw(img)
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = max(12, (w - tw) // 2)
        if pos == "top":
            ty = max(16, int(h * 0.06))
        elif pos == "center":
            ty = max(16, (h - th) // 2)
        else:
            ty = max(16, h - th - int(h * 0.07))
        # Subtle shadow for legibility
        draw.text((tx + 2, ty + 2), label, font=font, fill=(0, 0, 0))
        draw.text((tx, ty), label, font=font, fill=tcolor)
        applied.append(f'added text "{label}"')

    if not applied:
        # Subtle polish if generic "edit / enhance" request arrived
        rgb_fallback = img.convert("RGB")
        rgb_fallback = ImageEnhance.Contrast(rgb_fallback).enhance(1.12)
        rgb_fallback = ImageEnhance.Color(rgb_fallback).enhance(1.12)
        img = rgb_fallback
        applied.append("auto enhance (contrast + vibrance)")

    out_fmt = str(ops.get("output_format") or "png").lower().lstrip(".")
    if out_fmt == "jpeg":
        out_fmt = "jpg"
    if out_fmt not in ("png", "jpg", "webp"):
        out_fmt = "png"
    if img.mode == "RGBA" and out_fmt == "jpg":
        out_fmt = "png"

    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", src_path.stem).strip("_") or "photo"
    if not stem.startswith("edited_"):
        stem = f"edited_{stem}"
    candidate = dst_dir / f"{stem}.{out_fmt}"
    idx = 2
    while candidate.exists():
        candidate = dst_dir / f"{stem}_v{idx}.{out_fmt}"
        idx += 1

    save_kwargs: dict = {}
    if out_fmt == "jpg":
        save_kwargs["quality"] = int(ops.get("quality") or 90)
        save_kwargs["optimize"] = True
        img = img.convert("RGB")
    elif out_fmt == "webp":
        save_kwargs["quality"] = int(ops.get("quality") or 90)
    elif out_fmt == "png":
        save_kwargs["optimize"] = True

    img.save(candidate, **save_kwargs)
    img.close()
    gc.collect()
    return candidate, applied
