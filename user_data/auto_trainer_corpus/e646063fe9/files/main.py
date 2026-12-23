import urllib.request
from bs4 import BeautifulSoup

url = "https://example.com"
req = urllib.request.Request(
    url,
    headers={"User-Agent": "Mozilla/5.0"}
)

with urllib.request.urlopen(req, timeout=10) as response:
    html = response.read().decode("utf-8", errors="ignore")

soup = BeautifulSoup(html, "html.parser")
title = soup.title.string.strip() if soup.title and soup.title.string else "No title"
headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2"])[:5]]

print("Title:", title)
for item in headings:
    print("-", item)
