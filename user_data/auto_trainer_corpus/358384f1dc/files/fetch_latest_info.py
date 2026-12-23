from datetime import datetime, timezone
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup

def fetch_page_summary(url: str, max_chars: int = 1200) -> dict:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Invalid URL. Please provide a full http or https link.")

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; InfoFetcher/1.0)"
    }
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else "No title"
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
    clean_text = "\n".join(lines)[:max_chars]

    return {
        "url": url,
        "title": title,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "preview": clean_text,
    }

if __name__ == "__main__":
    sample_url = "https://example.com"
    try:
        data = fetch_page_summary(sample_url)
        print("Title:", data["title"])
        print("Fetched At:", data["fetched_at_utc"])
        print("--- Preview ---")
        print(data["preview"])
    except Exception as exc:
        print("Error:", exc)
