import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

from server import Handler, ThreadingHTTPServer


class LocalServerTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.host = f"127.0.0.1:{server.server_port}"

    def request(self, path="/api/chat", body=None, origin=None):
        client = http.client.HTTPConnection(self.host, timeout=3)
        self.addCleanup(client.close)
        client.request("GET" if body is None else "POST", path, body, {
            "Origin": origin or "http://" + self.host, "Content-Type": "application/json",
        })
        response = client.getresponse()
        return response.status, response.read()

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""})
    @patch("server.complete")
    def test_rejects_unconfigured_or_cross_origin_calls(self, complete):
        self.assertEqual(self.request(body="[]")[0], 503)
        self.assertEqual(self.request(body="[]", origin="https://example.org")[0], 403)
        complete.assert_not_called()

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "dummy"})
    @patch("server.complete", return_value="answer")
    def test_only_forwards_valid_messages(self, complete):
        self.assertEqual(self.request(body="{}")[0], 400)
        messages = [{"role": "user", "content": "question"}]
        status, data = self.request(body=json.dumps(messages))
        self.assertEqual((status, json.loads(data)), (200, {"content": "answer"}))
        complete.assert_called_once_with(messages, "dummy")

    def test_serves_pages_only(self):
        self.assertEqual(self.request("/server.py")[0], 404)
        for path in ("/", "/report-dashboard.html", "/index%20(12)%20(1).html"):
            status, data = self.request(path)
            self.assertEqual(status, 200)
            self.assertNotIn(b"Authorization", data)
            self.assertIn(b"./api/chat", data)
