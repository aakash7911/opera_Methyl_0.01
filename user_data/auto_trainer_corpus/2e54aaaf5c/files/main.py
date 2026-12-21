import urllib.request
from bs4 import BeautifulSoup

url = "https://example.com"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")

soup = BeautifulSoup(html, "html.parser")
for item in soup.select("h1, h2, h3, p")[:10]:
    text = " ".join(item.get_text().split())
    if text:
        print(text)
