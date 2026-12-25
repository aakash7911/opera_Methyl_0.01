from bs4 import BeautifulSoup
import requests

def get_page_headlines(url: str, limit: int = 5) -> list[str]:
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(url, headers=headers, timeout=10)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    headlines = []

    for tag in soup.find_all(["h1", "h2", "h3"]):
        text = tag.get_text(" ", strip=True)
        if text and text not in headlines:
            headlines.append(text)
        if len(headlines) >= limit:
            break

    return headlines

if __name__ == "__main__":
    sample_url = "https://example.com"
    for item in get_page_headlines(sample_url):
        print("-", item)
