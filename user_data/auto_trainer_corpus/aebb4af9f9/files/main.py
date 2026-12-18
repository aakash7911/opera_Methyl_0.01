from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

url = "https://example.com"
req = Request(url, headers={"User-Agent": "Mozilla/5.0"})

with urlopen(req, timeout=10) as response:
    html = response.read().decode("utf-8", errors="ignore")

soup = BeautifulSoup(html, "html.parser")
title = soup.title.string.strip() if soup.title and soup.title.string else "No title"
print("Title:", title)

for heading in soup.find_all(["h1", "h2"])[:5]:
    text = heading.get_text(" ", strip=True)
    if text:
        print("-", text)
