"""Methyl passwordless QR account system: JWT session tokens, colorful QR cards, and QR image recovery."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps, PngImagePlugin

from config import BASE_DIR
from storage import sanitize_id

QR_PREFIX = "METHYL1:"
_SECRET_FILE = BASE_DIR / "user_data" / ".methyl_jwt_secret"


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _get_jwt_secret() -> bytes:
    """Return stable signing secret (prefers env var or GITHUB_TOKEN so Render restarts preserve sessions)."""
    env_secret = os.getenv("METHYL_JWT_SECRET", "").strip()
    if env_secret:
        return hashlib.sha256(f"methyl:{env_secret}".encode("utf-8")).digest()
    gh_tok = os.getenv("GITHUB_TOKEN", "").strip()
    if gh_tok:
        return hashlib.sha256(f"methyl-gh:{gh_tok}".encode("utf-8")).digest()
    try:
        if _SECRET_FILE.is_file():
            val = _SECRET_FILE.read_text(encoding="utf-8").strip()
            if val:
                return hashlib.sha256(val.encode("utf-8")).digest()
        _SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        _SECRET_FILE.write_text(generated, encoding="utf-8")
        return hashlib.sha256(generated.encode("utf-8")).digest()
    except Exception:
        return hashlib.sha256(b"methyl-fallback-local-secret").digest()


def issue_jwt(user_id: str, recovery_key: str, *, ttl_seconds: int = 365 * 24 * 3600) -> str:
    """Create an HS256 JWT token storing the user's isolated account ID and recovery key."""
    uid = sanitize_id(user_id, "user")
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": uid,
        "rk": recovery_key,
        "iat": now,
        "exp": now + ttl_seconds,
        "iss": "methyl-ai",
    }
    h_part = _b64u_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_part = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_part}.{p_part}".encode("ascii")
    sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
    return f"{h_part}.{p_part}.{_b64u_encode(sig)}"


def verify_jwt(token: str) -> dict[str, Any] | None:
    """Verify an HS256 Methyl JWT and return its payload, or None if invalid/expired."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        return None
    try:
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        expected_sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
        actual_sig = _b64u_decode(parts[2])
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64u_decode(parts[1]).decode("utf-8"))
        if not isinstance(payload, dict) or not payload.get("sub"):
            return None
        exp = int(payload.get("exp") or 0)
        if exp and int(time.time()) > exp:
            return None
        return payload
    except Exception:
        return None


def make_qr_payload(user_id: str, recovery_key: str) -> str:
    """Build compact signed payload embedded inside the user's colorful QR code."""
    uid = sanitize_id(user_id, "user")
    body = f"{uid}:{recovery_key}"
    tag = hmac.new(_get_jwt_secret(), body.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
    return f"{QR_PREFIX}{body}:{tag}"


def parse_qr_payload(raw_text: str) -> tuple[str, str, bool] | None:
    """Parse `METHYL1:<user_id>:<recovery_key>:<sig>` -> (user_id, recovery_key, hmac_valid)."""
    text = (raw_text or "").strip()
    if not text.startswith(QR_PREFIX):
        return None
    parts = text[len(QR_PREFIX) :].split(":")
    if len(parts) != 3:
        return None
    uid = sanitize_id(parts[0], "")
    rk = parts[1].strip()
    tag = parts[2].strip()
    if not uid or len(rk) < 8:
        return None
    expected_tag = hmac.new(_get_jwt_secret(), f"{uid}:{rk}".encode("utf-8"), hashlib.sha256).hexdigest()[:12]
    return uid, rk, hmac.compare_digest(expected_tag, tag)


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _methyl_module_color(nx: float, ny: float) -> tuple[int, int, int]:
    """Deep high-contrast Methyl gradient (cyan-blue -> violet-purple -> magenta-pink) for white canvas."""
    t = max(0.0, min(1.0, 0.55 * nx + 0.45 * ny))
    if t < 0.5:
        return _lerp_color((2, 132, 199), (109, 40, 217), t * 2.0)  # deep cyan -> deep violet
    return _lerp_color((109, 40, 217), (190, 24, 93), (t - 0.5) * 2.0)  # deep violet -> deep pink


def _is_finder_module(r: int, c: int, n: int) -> str | None:
    if r < 7 and c < 7:
        return "tl"
    if r < 7 and c >= n - 7:
        return "tr"
    if r >= n - 7 and c < 7:
        return "bl"
    return None


def _load_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_methyl_qr_card_png(user_id: str, qr_payload: str) -> bytes:
    """Render a colorful Methyl-themed QR Account Card PNG with embedded recovery metadata."""
    import qrcode
    from qrcode.constants import ERROR_CORRECT_H

    uid = sanitize_id(user_id, "user")
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_H,
        box_size=1,
        border=2,
    )
    qr.add_data(qr_payload)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)

    # Card layout matching Methyl dark cosmic purple + cyan/violet/pink gradient
    card_w, card_h = 540, 650
    img = Image.new("RGBA", (card_w, card_h), (8, 5, 20, 255))
    draw = ImageDraw.Draw(img)

    # Diagonal cosmic background glow
    for y in range(card_h):
        ty = y / max(1, card_h - 1)
        bg = _lerp_color((14, 9, 34), (22, 12, 46), ty)
        draw.line([(0, y), (card_w, y)], fill=(*bg, 255))

    # Neon gradient border frame
    frame_inset = 10
    for step in range(4):
        c = _lerp_color((56, 189, 248), (236, 72, 153), step / 3.0)
        draw.rounded_rectangle(
            [frame_inset + step, frame_inset + step, card_w - frame_inset - step, card_h - frame_inset - step],
            radius=28 - step,
            outline=(*c, 220),
            width=2,
        )

    title_font = _load_font(28, bold=True)
    sub_font = _load_font(15, bold=True)
    id_font = _load_font(22, bold=True)
    foot_font = _load_font(14, bold=False)

    # Top Methyl header pill
    draw.rounded_rectangle([110, 30, card_w - 110, 68], radius=19, fill=(38, 22, 74, 255), outline=(168, 85, 247, 210), width=2)
    draw.text((card_w // 2, 49), "METHYL ACCOUNT QR", fill=(233, 213, 255, 255), font=sub_font, anchor="mm")
    draw.text((card_w // 2, 95), "Scan or Upload to Restore Chats", fill=(56, 189, 248, 255), font=foot_font, anchor="mm")

    # Crisp light QR pad with colorful rounded modules (high contrast for reliable scanning)
    qr_box_size = 380
    qr_x0 = (card_w - qr_box_size) // 2
    qr_y0 = 122
    draw.rounded_rectangle(
        [qr_x0 - 10, qr_y0 - 10, qr_x0 + qr_box_size + 10, qr_y0 + qr_box_size + 10],
        radius=26,
        fill=(139, 92, 246, 85),
    )
    draw.rounded_rectangle(
        [qr_x0, qr_y0, qr_x0 + qr_box_size, qr_y0 + qr_box_size],
        radius=22,
        fill=(250, 250, 255, 255),
    )

    inner_pad = 20
    usable = qr_box_size - 2 * inner_pad
    cell = max(4, usable // n)
    grid_px = cell * n
    qr_grid_x0 = qr_x0 + (qr_box_size - grid_px) // 2
    qr_grid_y0 = qr_y0 + (qr_box_size - grid_px) // 2
    finder_colors = {
        "tl": (2, 132, 199),   # bright deep sky blue
        "tr": (219, 39, 119),  # deep neon pink
        "bl": (124, 58, 237),  # deep royal purple
    }

    for r in range(n):
        for c in range(n):
            if not matrix[r][c]:
                continue
            mx0 = qr_grid_x0 + c * cell
            my0 = qr_grid_y0 + r * cell
            mx1 = mx0 + cell
            my1 = my0 + cell
            f_pos = _is_finder_module(r, c, n)
            color = finder_colors[f_pos] if f_pos else _methyl_module_color(c / max(1, n - 1), r / max(1, n - 1))
            if cell >= 6:
                draw.rounded_rectangle([mx0, my0, mx1 - 1, my1 - 1], radius=max(1, cell // 4), fill=(*color, 255))
            else:
                draw.rectangle([mx0, my0, mx1, my1], fill=(*color, 255))

    # Footer badge with embedded User ID
    id_box_y = qr_y0 + qr_box_size + 26
    draw.rounded_rectangle(
        [46, id_box_y, card_w - 46, id_box_y + 72],
        radius=18,
        fill=(28, 18, 56, 255),
        outline=(236, 72, 153, 180),
        width=2,
    )
    draw.text((card_w // 2, id_box_y + 22), f"USER ID: {uid}", fill=(248, 250, 252, 255), font=id_font, anchor="mm")
    draw.text(
        (card_w // 2, id_box_y + 50),
        "Keep this QR safe to open your library on any device",
        fill=(196, 181, 253, 255),
        font=foot_font,
        anchor="mm",
    )
    draw.text((card_w // 2, card_h - 26), "Methyl AI • Encrypted Account Pass", fill=(148, 163, 184, 255), font=foot_font, anchor="mm")

    meta = PngImagePlugin.PngInfo()
    meta.add_text("methyl_qr", qr_payload)
    meta.add_text("methyl_user_id", uid)

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", pnginfo=meta, optimize=True)
    return out.getvalue()


def decode_methyl_qr_from_bytes(image_bytes: bytes) -> str | None:
    """Decode a Methyl QR payload from PNG metadata and/or visual QR modules."""
    if not image_bytes:
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            # 1) Fast exact metadata read when uploaded directly from downloaded PNG
            meta_qr = str(img.info.get("methyl_qr") or "").strip()
            if meta_qr.startswith(QR_PREFIX):
                return meta_qr

            # 2) Visual QR decoding (works even on mobile screenshots, JPEG/WhatsApp re-saves, or photos)
            try:
                from pyzbar.pyzbar import decode as zbar_decode
            except Exception:
                zbar_decode = None

            if zbar_decode is not None:
                gray = ImageOps.grayscale(img)
                candidates = [gray]
                # Try boosted contrast & center/QR crop to ensure colorful modules decode fast
                w, h = gray.size
                if w > 300 and h > 300:
                    candidates.append(gray.crop((0, int(h * 0.12), w, int(h * 0.85))))
                candidates.append(ImageOps.autocontrast(gray, cutoff=2))
                # Threshold dark/colorful ink vs light paper background
                candidates.append(gray.point(lambda p: 0 if p < 180 else 255))

                for cand in candidates:
                    for item in zbar_decode(cand):
                        raw = item.data.decode("utf-8", errors="ignore").strip()
                        if raw:
                            return raw
    except Exception:
        return None
    return None
