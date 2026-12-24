import cv2

def trim_border(input_path: str, output_path: str, pad: int = 10) -> None:
    image = cv2.imread(input_path)
    if image is None:
        raise FileNotFoundError(f"画像を読み込めませんでした: {input_path}")

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)

    # 明るい背景（白や薄いグレー）を想定した反転二値化
    _, thresh = cv2.threshold(blurred, 240, 255, cv2.THRESH_BINARY_INV)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        cv2.imwrite(output_path, image)
        return

    x_min, y_min = image.shape[1], image.shape[0]
    x_max, y_max = 0, 0

    for cnt in contours:
        if cv2.contourArea(cnt) < 100:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        x_min = min(x_min, x)
        y_min = min(y_min, y)
        x_max = max(x_max, x + w)
        y_max = max(y_max, y + h)

    if x_max <= x_min or y_max <= y_min:
        cv2.imwrite(output_path, image)
        return

    h_img, w_img = image.shape[:2]
    x1 = max(0, x_min - pad)
    y1 = max(0, y_min - pad)
    x2 = min(w_img, x_max + pad)
    y2 = min(h_img, y_max + pad)

    cropped = image[y1:y2, x1:x2]
    cv2.imwrite(output_path, cropped)

if __name__ == "__main__":
    trim_border("input_scan.jpg", "output_cropped.jpg", pad=12)
