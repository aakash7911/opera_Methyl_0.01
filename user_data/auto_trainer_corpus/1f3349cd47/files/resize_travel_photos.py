from pathlib import Path
from PIL import Image, ImageOps

def optimize_images(input_dir: str, output_dir: str, max_width: int = 1600, quality: int = 82) -> None:
    src = Path(input_dir)
    dst = Path(output_dir)
    dst.mkdir(parents=True, exist_ok=True)

    supported = {".jpg", ".jpeg", ".png"}

    for file_path in src.iterdir():
        if not file_path.is_file() or file_path.suffix.lower() not in supported:
            continue

        with Image.open(file_path) as img:
            img = ImageOps.exif_transpose(img)

            if img.width > max_width:
                ratio = max_width / float(img.width)
                new_height = int(img.height * ratio)
                img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")

            out_file = dst / f"{file_path.stem}.jpg"
            img.save(out_file, format="JPEG", quality=quality, optimize=True, progressive=True)

if __name__ == "__main__":
    optimize_images("raw_photos", "compressed_photos", max_width=1600, quality=82)
