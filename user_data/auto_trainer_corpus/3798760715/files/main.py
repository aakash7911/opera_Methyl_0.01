from bs4 import BeautifulSoup
import urllib.request

def fetch_page_preview(url: str) -> str:
  req = urllib.request.Request(
      url, headers={"User-Agent": "Mozilla/5.0 (compatible; MethylBot/1.0)"}
  )
  with urllib.request.urlopen(req, timeout=10) as response:
    html = response.read().decode("utf-8", errors="ignore")

  soup = BeautifulSoup(html, "html.parser")
  for tag in soup(["script", "style", "noscript"]):
    tag.decompose()

  lines = [
      line.strip() for line in soup.get_text("\n").splitlines() if line.strip()
  ]
  return "\n".join(lines[:20])

if __name__ == "__main__":
  sample_url = "https://example.com"
  print(fetch_page_preview(sample_url))
