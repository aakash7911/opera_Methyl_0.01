import urllib.request
from bs4 import BeautifulSoup

def get_latest_lines(url: str, limit: int = 10) -> list[str]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        html = response.read().decode("utf-8", errors="ignore")

    soup = BeautifulSoup(html, "html.parser")
    lines = [
        line.strip()
        for line in soup.get_text(separator="\n").splitlines()
        if line.strip()
    ]
    return lines[:limit]

if __name__ == "__main__":
    sample_url = "https://example.com"
    for item in get_latest_lines(sample_url, limit=5):
        print(item)
