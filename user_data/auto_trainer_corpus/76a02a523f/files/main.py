import urllib.request
from html.parser import HTMLParser

class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip_tag = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.skip_tag = True

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.skip_tag = False

    def handle_data(self, data):
        if not self.skip_tag:
            cleaned = " ".join(data.split())
            if cleaned:
                self.parts.append(cleaned)

def fetch_latest_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; MethylBot/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        html = response.read().decode("utf-8", errors="ignore")

    parser = TextExtractor()
    parser.feed(html)
    return "\n".join(parser.parts)

if __name__ == "__main__":
    sample_url = "https://example.com"
    print(fetch_latest_text(sample_url)[:1000])
