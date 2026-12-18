import urllib.request
from bs4 import BeautifulSoup

url = "https://example.com"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")

soup = BeautifulSoup(html, "html.parser")
for item in soup.find_all(["h1", "h2", "h3"])[:10]:
    text = item.get_text(" ", strip=True)
    if text:
        print("-", text)
