"""Optional local JOBO server. Never expose this single-user helper publicly."""

import http.client
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
MAX_PROVIDER_BYTES = 1024 * 1024
PAGES = {p.name: p for p in ROOT.iterdir()
         if p.suffix in (".html", ".png") and p.is_file() and not p.is_symlink()}


def complete(messages, key):
    payload = json.dumps(dict(model="deepseek-chat", messages=messages,
                              temperature=0.7, max_tokens=1000))
    connection = http.client.HTTPSConnection("api.deepseek.com", timeout=45)
    try:
        connection.request("POST", "/v1/chat/completions", payload, {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Provider request failed")
        # Bound memory even when a proxy omits Content-Length or sends a chunked body.
        body = response.read(MAX_PROVIDER_BYTES + 1)
        if len(body) > MAX_PROVIDER_BYTES:
            raise ValueError("Provider response too large")
        return json.loads(body)["choices"][0]["message"]["content"]
    finally:
        connection.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Report URLs can include private consultation details.
        pass

    def reply(self, status, data=b"", mime="application/json"):
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        name = unquote(urlsplit(self.path).path[1:]) or "index.html"
        if not self.valid_host() or name not in PAGES:
            return self.reply(404)
        mime = "image/png" if name.endswith(".png") else "text/html; charset=utf-8"
        self.reply(200, PAGES[name].read_bytes(), mime)

    def do_POST(self):
        if (self.path != "/api/chat" or not self.valid_host()
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get_content_type() != "application/json"):
            return self.reply(403)
        key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if not key:
            return self.reply(503)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 131072:
                return self.reply(413)
            messages = json.loads(self.rfile.read(size))
            if not isinstance(messages, list) or not messages or not all(
                isinstance(m, dict) and set(m) == {"role", "content"}
                and m["role"] in ("system", "user", "assistant")
                and isinstance(m["content"], str) for m in messages
            ):
                return self.reply(400)
        except (ValueError, RecursionError):
            return self.reply(400)
        try:
            content = complete(messages, key)
            if not isinstance(content, str):
                raise ValueError
        except (OSError, http.client.HTTPException, ValueError, TypeError,
                KeyError, IndexError, RecursionError):
            return self.reply(502)
        self.reply(200, json.dumps({"content": content}).encode())


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        print("JOBO http://127.0.0.1:8765/")
        server.serve_forever()
