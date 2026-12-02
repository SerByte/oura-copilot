from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from oura_copilot.mcp import call_tool, handle_request

from .fixtures import seed_store


class MCPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / "oura.db"
        os.environ["OURA_COPILOT_DB"] = str(self.db_path)
        os.environ["OURA_COPILOT_STORAGE"] = "file"
        from oura_copilot.db import Store

        with Store() as store:
            seed_store(store)

    def tearDown(self) -> None:
        os.environ.pop("OURA_COPILOT_DB", None)
        os.environ.pop("OURA_COPILOT_STORAGE", None)
        self.tempdir.cleanup()

    def test_initialize(self) -> None:
        response = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"},
            }
        )
        self.assertIsNotNone(response)
        self.assertEqual(response["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(response["result"]["serverInfo"]["name"], "oura-copilot")

    def test_tools_list(self) -> None:
        response = handle_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        )
        names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertEqual(
            names,
            {
                "today",
                "week",
                "trend",
                "report",
                "radar",
                "forecast",
                "sleep",
                "breakdown",
                "pulse",
                "coach",
                "health",
                "detective",
                "experiments",
                "experiment_report",
                "query",
                "status",
                "sync",
            },
        )

    def test_tool_calls(self) -> None:
        today = call_tool("today", {})
        self.assertFalse(today["isError"])
        self.assertIn("Сон:", today["content"][0]["text"])

        week = call_tool("week", {"days": 7})
        self.assertFalse(week["isError"])
        self.assertIn("Среднее", week["content"][0]["text"])

        trend = call_tool("trend", {"metric": "sleep", "days": 8})
        self.assertFalse(trend["isError"])
        self.assertIn("Сон", trend["content"][0]["text"])

        report = call_tool("report", {"days": 8})
        self.assertFalse(report["isError"])
        self.assertIn("## Корреляции", report["content"][0]["text"])

        radar = call_tool("radar", {"days": 8})
        self.assertFalse(radar["isError"])
        self.assertIn("Радар", radar["content"][0]["text"])

        forecast = call_tool("forecast", {"bedtime": "23:00", "wake": "07:00"})
        self.assertFalse(forecast["isError"])
        self.assertIn("Цифровой двойник", forecast["content"][0]["text"])

        sleep = call_tool("sleep", {})
        self.assertFalse(sleep["isError"])
        self.assertIn("Гипнограмма", sleep["content"][0]["text"])

        pulse = call_tool("pulse", {"hours": 12})
        self.assertFalse(pulse["isError"])
        self.assertIn("Пульс", pulse["content"][0]["text"])

        coach = call_tool("coach", {})
        self.assertFalse(coach["isError"])
        self.assertIn("План на", coach["content"][0]["text"])

        health = call_tool("health", {"days": 7})
        self.assertFalse(health["isError"])
        self.assertIn("Apple Health", health["content"][0]["text"])

        detective = call_tool(
            "detective", {"days": 14, "weather": False, "calendar": False}
        )
        self.assertFalse(detective["isError"])
        self.assertIn("Детектив", detective["content"][0]["text"])

        from oura_copilot.db import Store
        from oura_copilot.experiments import start_experiment

        with Store() as store:
            start_experiment(store, "тестовый эксперимент", days=7)

        experiments = call_tool("experiments", {})
        self.assertFalse(experiments["isError"])
        self.assertIn("тестовый эксперимент", experiments["content"][0]["text"])

        report = call_tool("experiment_report", {"name": "тестовый эксперимент"})
        self.assertFalse(report["isError"])
        self.assertIn("Эксперимент", report["content"][0]["text"])

        query = call_tool(
            "query",
            {"sql": "SELECT day, sleep_score FROM v_daily ORDER BY day", "limit": 5},
        )
        self.assertFalse(query["isError"])
        self.assertIn("sleep_score", query["content"][0]["text"])

        status = call_tool("status", {})
        self.assertFalse(status["isError"])
        self.assertIn("Oura Copilot", status["content"][0]["text"])

    def test_sync_without_auth(self) -> None:
        result = call_tool("sync", {"days": 7})
        self.assertTrue(result["isError"])
        self.assertIn("Нет токена", result["content"][0]["text"])

    def test_notification_returns_none(self) -> None:
        self.assertIsNone(
            handle_request(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                    "params": {},
                }
            )
        )

    def test_unknown_method(self) -> None:
        response = handle_request(
            {"jsonrpc": "2.0", "id": 9, "method": "nope", "params": {}}
        )
        self.assertEqual(response["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
