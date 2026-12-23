import urllib.request
from bs4 import BeautifulSoup

def fetch_latest_info(url: str, max_chars: int = 800) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; InfoFetcher/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode("utf-8", errors="replace")
        last_modified = resp.headers.get("Last-Modified")

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else "No Title"
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
    snippet = "\n".join(lines)[:max_chars]

    return {
        "url": url,
        "title": title,
        "last_modified": last_modified,
        "snippet": snippet,
    }

if __name__ == "__main__":
    sample_url = "https://example.com"
    data = fetch_latest_info(sample_url)
    print("Title:", data["title"])
    print("Last-Modified:", data["last_modified"])
    print("Snippet:\n", data["snippet"])
