"""Fetch a page and return its visible text, whitespace-normalised (used to verify real-site quotes)."""
import sys, re, html, urllib.request
UA = "realdesk-eval-check/1.0 (test-set verification)"
def text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    raw = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    t = re.sub(r"<[^>]+>", " ", raw)
    t = html.unescape(t)
    for ch in "\xa0\u2009\u202f": t = t.replace(ch, " ")
    return re.sub(r"\s+", " ", t)
if __name__ == "__main__":
    for u in sys.argv[1:]:
        print(len(text(u)), u)
