"""Serve the GUI and its same-origin document and rating endpoints."""
import json
import os
from pathlib import Path
from wsgiref.simple_server import make_server

from autofill import suggest
from rater import MAX_TEXT, discover, extract, rate

PUBLIC = Path(__file__).parent / "public"
STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
LIMIT = 10 * 1024 * 1024


def response(start, status, body, mime="application/json", extra=()):
    if not isinstance(body, bytes):
        body = json.dumps(body, ensure_ascii=False).encode()
    start(status, [("Content-Type", mime + "; charset=utf-8"),
                   ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                   ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                   ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'"),
                   *extra])
    return [body]


def application(environ, start):
    path = environ["PATH_INFO"]
    method = environ["REQUEST_METHOD"]
    if path == "/healthz" and method == "GET":
        return response(start, "200 OK", {"status": "ok"})
    if method == "GET" and path in STATIC:
        filename, mime = STATIC[path]
        return response(start, "200 OK", (PUBLIC / filename).read_bytes(), mime)
    if method != "POST" or path not in {"/extract", "/discover", "/rate"}:
        return response(start, "404 Not Found", {"error": "Page not found."})
    if environ.get("HTTP_SEC_FETCH_SITE") == "cross-site":
        return response(start, "403 Forbidden", {"error": "Open the IP Rater directly."})
    try:
        size = int(environ.get("CONTENT_LENGTH") or "0")
        if not 0 < size <= LIMIT:
            raise ValueError("Send a nonempty file or request up to 10 MB.")
        body = environ["wsgi.input"].read(size)
        if path == "/extract":
            kind = environ.get("HTTP_X_FILE_KIND", "")
            try:
                result = extract(kind, body)
            except ValueError:
                raise
            except Exception as error:
                raise ValueError("Could not read this document. Check the file format and try again.") from error
        else:
            data = json.loads(body)
            if path == "/discover":
                text = data["text"].strip()
                if not 30 <= len(text) <= MAX_TEXT:
                    raise ValueError("Enter between 30 and 120,000 characters of document text.")
                assets = discover(text)
                result = [{**asset, "suggested": suggest(text, asset["type"], len(assets) == 1, asset["excerpt"])}
                          for asset in assets]
            else:
                result = rate(data)
        return response(start, "200 OK", result)
    except ValueError as error:
        return response(start, "400 Bad Request", {"error": str(error)})
    except (AttributeError, KeyError, TypeError):
        return response(start, "400 Bad Request", {"error": "Check the submitted fields."})


if __name__ == "__main__":
    with make_server("127.0.0.1", int(os.environ.get("PORT", 8000)), application) as server:
        print("IP Rater is running locally.", flush=True)
        server.serve_forever()
