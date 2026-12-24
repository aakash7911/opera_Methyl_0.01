from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

def get_latest_headlines(url: str, limit: int = 10) -> list[dict[str, str]]:
  headers = {"User-Agent": "Mozilla/5.0 (compatible; InfoFetcher/1.0)"}
  response = requests.get(url, headers=headers, timeout=15)
  response.raise_for_status()

  soup = BeautifulSoup(response.text, "html.parser")
  results = []

  for tag in soup.find_all(["h1", "h2", "h3"]):
    text = " ".join(tag.get_text().split())
    link = tag.find("a", href=True)
    href = urljoin(url, link["href"]) if link else url
    if text and {"title": text, "url": href} not in results:
      results.append({"title": text, "url": href})
    if len(results) >= limit:
      break

  return results

if __name__ == "__main__":
  sample_url = "https://example.com"
  items = get_latest_headlines(sample_url, limit=5)
  for item in items:
    print(f"- {item['title']} ({item['url']})")
