from __future__ import annotations

import json
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from oura_copilot.auth import exchange_code


class TokenHandler(BaseHTTPRequestHandler):
    received: dict[str, list[str]] = {}

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        type(self).received = urllib.parse.parse_qs(body)
        payload = {
            "access_token": "access",
            "refresh_token": "refresh",
            "expires_in": 3600,
            "token_type": "bearer",
            "scope": "daily personal",
        }
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt: str, *args) -> None:
        return


class ExchangeTests(unittest.TestCase):
    def test_exchange_code(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), TokenHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch(
                "oura_copilot.auth.TOKEN_URL",
                f"http://127.0.0.1:{port}/token",
            ):
                payload = exchange_code(
                    "client",
                    "secret",
                    "code",
                    "http://127.0.0.1:8765/callback",
                    "verifier",
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(payload["access_token"], "access")
        self.assertEqual(payload["refresh_token"], "refresh")
        self.assertEqual(TokenHandler.received["grant_type"], ["authorization_code"])
        self.assertEqual(TokenHandler.received["code_verifier"], ["verifier"])
        self.assertEqual(TokenHandler.received["client_id"], ["client"])
        self.assertEqual(TokenHandler.received["client_secret"], ["secret"])


if __name__ == "__main__":
    unittest.main()
