from urllib.request import urlopen
from bs4 import BeautifulSoup

def get_latest_headlines(url: str, limit: int = 5) -> list[str]:
    html = urlopen(url, timeout=15).read().decode("utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")

    headlines = []
    for tag in soup.find_all(["h1", "h2", "h3", "a"]):
        text = " ".join(tag.get_text().split())
        if len(text) >= 25 and text not in headlines:
            headlines.append(text)
        if len(headlines) >= limit:
            break
    return headlines

if __name__ == "__main__":
    sample_url = "https://example.com"
    for item in get_latest_headlines(sample_url):
        print("-", item)
