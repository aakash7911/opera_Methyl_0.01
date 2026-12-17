import urllib.request
from bs4 import BeautifulSoup

def get_latest_headlines(url: str, limit: int = 5) -> list[str]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        html = response.read().decode("utf-8", errors="ignore")

    soup = BeautifulSoup(html, "html.parser")
    items = []

    for tag in soup.find_all(["h1", "h2", "h3", "a"]):
        text = " ".join(tag.get_text().split())
        if len(text) > 25 and text not in items:
            items.append(text)
        if len(items) >= limit:
            break

    return items

if __name__ == "__main__":
    sample_url = "https://example.com"
    for line in get_latest_headlines(sample_url):
        print("-", line)
