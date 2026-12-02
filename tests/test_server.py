from __future__ import annotations

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from oura_copilot.db import Store
from oura_copilot.server import Handler, icon, summary_payload

from .fixtures import seed_store


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        os.environ["OURA_COPILOT_DB"] = str(Path(self.tempdir.name) / "oura.db")
        os.environ["OURA_COPILOT_STORAGE"] = "file"
        os.environ["OURA_LANG"] = "en"
        with Store() as store:
            seed_store(store)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.token = "test-token"
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        os.environ.pop("OURA_COPILOT_DB", None)
        os.environ.pop("OURA_COPILOT_STORAGE", None)
        os.environ.pop("OURA_LANG", None)
        self.tempdir.cleanup()

    def _get(self, path: str, headers: dict[str, str] | None = None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        body = response.read()
        result = response.status, dict(response.getheaders()), body
        connection.close()
        return result

    def _post(self, path: str, payload: dict, headers: dict[str, str] | None = None):
        body = json.dumps(payload).encode("utf-8")
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers or {})
        request_headers["Content-Length"] = str(len(body))
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        connection.request("POST", path, body=body, headers=request_headers)
        response = connection.getresponse()
        response_body = response.read()
        result = response.status, dict(response.getheaders()), response_body
        connection.close()
        return result

    def test_auth_and_cookie_redirect(self) -> None:
        status, _, _ = self._get("/")
        self.assertEqual(status, 401)

        status, headers, _ = self._get("/?token=test-token")
        self.assertEqual(status, 302)
        self.assertIn("oura_token=test-token", headers.get("Set-Cookie", ""))
        self.assertEqual(headers.get("Location"), "/")

        status, _, body = self._get("/", {"Cookie": "oura_token=test-token"})
        self.assertEqual(status, 200)
        self.assertIn(b"<title>Oura Copilot</title>", body)

    def test_summary_api(self) -> None:
        with mock.patch("oura_copilot.server._weather", return_value=None):
            status, headers, body = self._get(
                "/api/summary", {"X-Oura-Token": "test-token"}
            )
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        payload = json.loads(body)
        self.assertFalse(payload["empty"])
        self.assertIsNotNone(payload["scores"]["readiness"])
        self.assertEqual(len(payload["week"]), 7)
        self.assertIn("month", payload)
        self.assertLessEqual(len(payload["month"]), 30)
        self.assertEqual(payload["month"][-1], payload["week"][-1])
        self.assertIn("last_sync", payload)
        self.assertIn("rhr", payload["week"][0])
        self.assertIn("duration", payload["week"][0])
        self.assertIn("steps", payload["week"][0])
        self.assertIn("awakenings", payload["sleep"]["structure"])
        self.assertIn("longest_deep_min", payload["sleep"]["structure"])
        self.assertIn("baseline", payload["sleep"]["structure"])
        self.assertIn("trend", payload["breakdown"])
        self.assertIn("radar", payload)
        self.assertIn("forecast", payload)
        self.assertIn("highlights", payload)
        self.assertIn("circadian", payload)
        self.assertIn("pulse", payload)
        self.assertIn("hypnogram", payload)
        self.assertIn("days_left", payload["battery"])
        self.assertIn("rate_per_day", payload["battery"])
        self.assertIn("status", payload["battery"])

    def test_brief_api(self) -> None:
        status, headers, body = self._get(
            "/api/brief?weather=0&calendar=0&token=test-token"
        )
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers.get("Content-Type", ""))
        self.assertIn("Night:", body.decode("utf-8"))

    def test_ask_api_fast(self) -> None:
        status, headers, body = self._get(
            "/api/ask?q=%D0%BA%D0%B0%D0%BA+%D1%8F+%D1%81%D0%BF%D0%B0%D0%BB"
            "&fast=1&token=test-token"
        )
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers.get("Content-Type", ""))
        text = body.decode("utf-8")
        self.assertIn("Readiness", text)
        self.assertIn("not medical advice", text)

    def test_ask_api_requires_question(self) -> None:
        status, _, body = self._get(
            "/api/ask?token=test-token", {"X-Oura-Token": "test-token"}
        )
        self.assertEqual(status, 400)
        self.assertIn("q", json.loads(body)["error"])

    def test_static_assets(self) -> None:
        status, _, body = self._get("/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], "Oura Copilot")

        status, headers, body = self._get("/icon-180.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"))

        status, _, body = self._get("/sw.js")
        self.assertEqual(status, 200)
        self.assertIn(b"self.addEventListener", body)

    def test_post_health_ingest_and_tag(self) -> None:
        status, _, body = self._post(
            "/api/health/ingest",
            {
                "day": "2026-11-10",
                "steps": 9123,
                "sleep_hours": 7.4,
                "spo2": 0.965,
                "hrv_sdnn": 48,
                "source": "Shortcut",
            },
            {"X-Oura-Token": "test-token"},
        )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["document"]["steps"], 9123)
        self.assertAlmostEqual(payload["document"]["spo2"], 96.5)

        status, _, body = self._post(
            "/api/tag",
            {"tag": "кофеин", "note": "2 чашки"},
            {"X-Oura-Token": "test-token"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

        status, _, body = self._get(
            "/api/summary", {"X-Oura-Token": "test-token"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["tags"], ["кофеин"])

    def test_post_requires_token(self) -> None:
        status, _, _ = self._post("/api/tag", {"tag": "x"})
        self.assertEqual(status, 401)

    def test_post_validates_payload(self) -> None:
        status, _, body = self._post(
            "/api/health/ingest",
            {"steps": -1},
            {"X-Oura-Token": "test-token"},
        )
        self.assertEqual(status, 400)
        self.assertIn("out of range", json.loads(body)["error"])

    def test_summary_payload_structure(self) -> None:
        with mock.patch("oura_copilot.server._weather", return_value=None):
            with Store() as store:
                payload = summary_payload(store)
        self.assertEqual(payload["day"], payload["day"][:10])
        self.assertIn("hours", payload["sleep"])
        self.assertIn("breakdown", payload)
        self.assertIn("coach", payload)
        self.assertIn("hrv", payload["vitals"])
        self.assertIsInstance(payload["experiments"], list)

    def test_icon_sizes(self) -> None:
        for size in (180, 512):
            data = icon(size)
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(data), 1000)


if __name__ == "__main__":
    unittest.main()
