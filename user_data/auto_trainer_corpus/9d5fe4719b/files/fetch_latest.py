import urllib.request
import re

url = "https://example.com"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=10) as response:
    html = response.read().decode("utf-8", errors="ignore")

title_match = re.search(r"<title>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
title = title_match.group(1).strip() if title_match else "No title found"
print("Page Title:", title)
