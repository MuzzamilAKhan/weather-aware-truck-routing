"""Check built frontend and API health without external provider requests.

Run via manage.py shell with --settings=config.production.
"""
from html.parser import HTMLParser
from django.conf import settings
from django.test import Client


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        url = attrs.get("src") if tag == "script" else attrs.get("href") if tag == "link" else None
        if url and url.startswith("/assets/"):
            self.paths.append(url)


def main():
    assert not settings.DEBUG
    host = next(h for h in settings.ALLOWED_HOSTS if h and not h.startswith(".") and h != "*")
    client = Client(HTTP_HOST=host)
    home = client.get("/", secure=True)
    assert home.status_code == 200, f"Homepage HTTP {home.status_code}"
    body = b"".join(home.streaming_content) if home.streaming else home.content
    home.close()
    parser = Assets()
    parser.feed(body.decode("utf-8"))
    assert parser.paths, "No Vite assets found in HTML"
    print("Homepage: HTTP 200")
    for path in parser.paths:
        response = client.get(path, secure=True)
        assert response.status_code == 200, f"Asset {path}: HTTP {response.status_code}"
        response.close()
        print(f"Asset: {path} HTTP 200")
    health = client.get("/api/v1/health/", secure=True)
    assert health.status_code == 200 and health.json()["status"] == "healthy"
    print("API health: HTTP 200")
    assert client.get("/api/v1/not-a-real-endpoint/", secure=True).status_code == 404
    print("Unknown API URL: HTTP 404")
    print("RESULT: Production static and API checks PASSED")
