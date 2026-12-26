"""Baixa la lletra Outfit un cop i la incrusta a la pàgina, perquè l'app no faci servir internet."""
import base64, re, sys, urllib.request
CSS = "https://fonts.googleapis.com/css2?family=Outfit:wght@400..700&display=swap"

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15"}), timeout=20).read()

if sys.argv[1] == "--inline":
    css, page = open(sys.argv[2]).read(), open(sys.argv[3]).read()
    page, n = re.subn(r'<link rel="stylesheet" href="https://fonts\.googleapis[^>]+>', lambda m: "<style>" + css + "</style>", page)
    assert n == 1
    open(sys.argv[4], "w").write(page)
else:
    css = get(CSS).decode()
    css = re.sub(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", lambda m: "url(data:font/woff2;base64,%s)" % base64.b64encode(get(m[1])).decode(), css)
    assert "base64" in css
    open(sys.argv[1], "w").write(css)
