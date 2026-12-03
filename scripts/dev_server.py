#!/usr/bin/env python3
"""Local server: static files from public/ plus the API, like Vercel's routing."""
import functools
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))

from index import handler  # noqa: E402

# Same list as the rewrite in vercel.json: each catalog group has its own address.
GROUP_PATHS = {"/" + slug for slug in (
    "packs pesas-rusas mancuernas chalecos-con-peso tobilleras resistencia funcional guantes-de-box rollers "
    "accesorios box cardio pesas yoga"
).split()}


class DevHandler(handler, SimpleHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith(("/api/", "/producto/")) or path in ("/sitemap.xml", "/meta-catalogo.csv"):
            return handler.do_GET(self)
        if path in ("/admin", "/privacidad", "/terminos", "/envios", "/cambios-y-devoluciones", "/libro-de-reclamaciones"):
            self.path = path + ".html"
        elif path in GROUP_PATHS:
            self.path = "/index.html"
        return SimpleHTTPRequestHandler.do_GET(self)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    bound = functools.partial(DevHandler, directory=os.path.join(ROOT, "public"))
    ThreadingHTTPServer(("127.0.0.1", port), bound).serve_forever()
