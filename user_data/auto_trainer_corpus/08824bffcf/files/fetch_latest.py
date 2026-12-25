import urllib.request
from bs4 import BeautifulSoup

url = "https://example.com"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")

soup = BeautifulSoup(html, "html.parser")
title = soup.title.string.strip() if soup.title and soup.title.string else "No title"
print("Title:", title)

for p in soup.find_all("p")[:5]:
    text = p.get_text(" ", strip=True)
    if text:
        print("-", text)
