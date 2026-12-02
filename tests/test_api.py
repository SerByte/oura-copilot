from __future__ import annotations

import unittest

from oura_copilot.api import OuraClient


class APITests(unittest.TestCase):
    def test_collection_paths(self) -> None:
        client = OuraClient(access_token="test")
        self.assertEqual(
            client._collection_path("daily_sleep"),
            "/v2/usercollection/daily_sleep",
        )
        self.assertEqual(
            client._collection_path("vo2_max"),
            "/v2/usercollection/vO2_max",
        )

    def test_sandbox_path(self) -> None:
        client = OuraClient(access_token="test", sandbox=True)
        self.assertEqual(
            client._collection_path("daily_sleep"),
            "/v2/sandbox/usercollection/daily_sleep",
        )


if __name__ == "__main__":
    unittest.main()
