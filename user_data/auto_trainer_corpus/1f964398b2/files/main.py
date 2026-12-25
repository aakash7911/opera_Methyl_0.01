import os
import shutil
import cv2

def is_blurry(image_path: str, threshold: float = 100.0) -> tuple[bool, float]:
    image = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if image is None:
        return False, -1.0
    laplacian_var = cv2.Laplacian(image, cv2.CV_64F).var()
    return laplacian_var < threshold, laplacian_var

def separate_blurry_images(
    input_dir: str,
    blurry_dir: str,
    threshold: float = 100.0,
    extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".bmp", ".webp"),
) -> None:
    os.makedirs(blurry_dir, exist_ok=True)

    for filename in os.listdir(input_dir):
        src_path = os.path.join(input_dir, filename)
        if not os.path.isfile(src_path):
            continue
        if not filename.lower().endswith(extensions):
            continue

        blurry, score = is_blurry(src_path, threshold=threshold)
        if blurry:
            dst_path = os.path.join(blurry_dir, filename)
            shutil.move(src_path, dst_path)
            print(f"Moved (blur score={score:.2f}): {filename}")

if __name__ == "__main__":
    INPUT_FOLDER = "all_photos"
    BLURRY_FOLDER = "blurry_photos"
    BLUR_THRESHOLD = 100.0

    separate_blurry_images(
        input_dir=INPUT_FOLDER,
        blurry_dir=BLURRY_FOLDER,
        threshold=BLUR_THRESHOLD,
    )
