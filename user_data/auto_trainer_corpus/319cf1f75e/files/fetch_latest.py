import sys
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

def fetch_headlines(url: str, limit: int = 5) -> dict:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; MethylInfoFetcher/1.0)"
    }
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else "No Title"

    headlines = []
    for tag in soup.find_all(["h1", "h2", "h3"]):
        text = " ".join(tag.get_text().split())
        link = tag.find("a", href=True)
        href = urljoin(url, link["href"]) if link else url
        if text and text not in [item["headline"] for item in headlines]:
            headlines.append({"headline": text, "url": href})
        if len(headlines) >= limit:
            break

    return {
        "page_title": title,
        "source_url": url,
        "headlines": headlines,
    }

if __name__ == "__main__":
    target_url = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    try:
        data = fetch_headlines(target_url)
        print("Page:", data["page_title"])
        for idx, item in enumerate(data["headlines"], start=1):
            print(f"{idx}. {item['headline']} ({item['url']})")
    except requests.RequestException as exc:
        print(f"Fetch error: {exc}")
