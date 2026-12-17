import sys
from bs4 import BeautifulSoup
import requests

def get_headings(url: str) -> list[str]:
  headers = {"User-Agent": "Mozilla/5.0"}
  response = requests.get(url, headers=headers, timeout=15)
  response.raise_for_status()
  soup = BeautifulSoup(response.text, "html.parser")
  return [tag.get_text(strip=True) for tag in soup.find_all(["h1", "h2"]) if tag.get_text(strip=True)]

if __name__ == "__main__":
  target_url = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
  for idx, heading in enumerate(get_headings(target_url), start=1):
    print(f"{idx}. {heading}")
