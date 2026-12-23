import re
from urllib.request import Request, urlopen

def fetch_clean_text(url: str) -> str:
  req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
  with urlopen(req, timeout=10) as resp:
    html = resp.read().decode("utf-8", errors="ignore")
  html = re.sub(
      r"<(script|style).*?>.*?</\1>", " ", html, flags=re.S | re.I
  )
  text = re.sub(r"<[^>]+>", " ", html)
  return re.sub(r"\s+", " ", text).strip()

if __name__ == "__main__":
  sample_url = "https://example.com"
  print(fetch_clean_text(sample_url)[:300])
