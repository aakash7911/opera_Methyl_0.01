from datetime import datetime, timezone
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

def get_latest_page_info(url: str) -> dict:
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; MethylResearch/1.0)",
            "Cache-Control": "no-cache",
        },
    )
    with urlopen(req, timeout=15) as response:
        html = response.read().decode("utf-8", errors="ignore")
        last_modified = response.headers.get("Last-Modified")

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else "No title"
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
    preview = "\n".join(lines[:25])

    return {
        "url": url,
        "title": title,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "last_modified_header": last_modified,
        "preview": preview,
    }

if __name__ == "__main__":
    sample_url = "https://example.com"
    info = get_latest_page_info(sample_url)
    print("Title:", info["title"])
    print("Fetched at:", info["fetched_at"])
    print("Last-Modified:", info["last_modified_header"])
    print("Preview:\n", info["preview"])
