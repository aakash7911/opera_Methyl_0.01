import urllib.request

url = "https://example.com"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=10) as response:
    html = response.read().decode("utf-8", errors="ignore")
    print(html[:500])
