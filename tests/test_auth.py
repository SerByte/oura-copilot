from __future__ import annotations

import socket
import threading
import time
import unittest
import urllib.error
import urllib.request

from oura_copilot.auth import build_authorize_url, pkce_pair, wait_for_callback


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class AuthTests(unittest.TestCase):
    def test_pkce_pair(self) -> None:
        verifier, challenge = pkce_pair()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        self.assertTrue(challenge)
        self.assertNotIn("=", challenge)

    def test_authorize_url(self) -> None:
        url = build_authorize_url(
            "client-id",
            "http://127.0.0.1:8765/callback",
            "state",
            "challenge",
        )
        self.assertIn("response_type=code", url)
        self.assertIn("client_id=client-id", url)
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("state=state", url)

    def test_callback(self) -> None:
        port = _free_port()
        state = "expected-state"

        def hit_callback() -> None:
            for _ in range(100):
                try:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/callback?code=XYZ&state={state}",
                        timeout=2,
                    ).read()
                    return
                except (urllib.error.URLError, ConnectionError):
                    time.sleep(0.02)

        thread = threading.Thread(target=hit_callback, daemon=True)
        thread.start()
        code = wait_for_callback(port, state, timeout=5)
        thread.join(timeout=2)
        self.assertEqual(code, "XYZ")


if __name__ == "__main__":
    unittest.main()
