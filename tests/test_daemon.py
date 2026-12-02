from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from oura_copilot.daemon import (
    Alert,
    collect_alerts,
    due_alerts,
    format_alerts,
    mark_sent,
    notify_telegram,
    status_text,
    tick,
)
from oura_copilot.db import Store
from oura_copilot.util import local_now, local_today

from .fixtures import seed_store


class DaemonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        seed_store(self.store)
        self.tempdir = tempfile.TemporaryDirectory()
        self.state_path = Path(self.tempdir.name) / "state.json"

    def tearDown(self) -> None:
        self.store.close()
        self.tempdir.cleanup()

    def test_collects_low_battery_and_readiness(self) -> None:
        self.store.upsert_documents(
            "ring_battery_level",
            [
                {
                    "timestamp": local_now().isoformat(),
                    "level": 12,
                    "charging": False,
                }
            ],
        )
        self.store.upsert_documents(
            "daily_readiness",
            [
                {
                    "id": "low-readiness",
                    "day": local_today().isoformat(),
                    "score": 55,
                }
            ],
        )
        alerts = collect_alerts(self.store)
        keys = {alert.key for alert in alerts}
        self.assertIn("battery-low", keys)
        self.assertIn(f"readiness-low-{local_today().isoformat()}", keys)
        text = format_alerts(alerts)
        self.assertIn("Батарея", text)

    def test_wind_down_before_bedtime(self) -> None:
        now = local_now().replace(hour=22, minute=10, second=0, microsecond=0)
        alerts = collect_alerts(self.store, now=now)
        keys = {alert.key for alert in alerts}
        self.assertIn(f"wind-down-{now.date().isoformat()}", keys)

    def test_cooldowns(self) -> None:
        now = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)
        alert = Alert("test", "Test", "Message", cooldown_seconds=3600)
        state = {"sent": {"test": now.isoformat()}}
        self.assertEqual(due_alerts([alert], state, now), [])
        state["sent"]["test"] = (now - timedelta(hours=2)).isoformat()
        self.assertEqual(len(due_alerts([alert], state, now)), 1)

    def test_mark_sent_prunes_old(self) -> None:
        now = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)
        state = {"sent": {"old": (now - timedelta(days=40)).isoformat()}}
        mark_sent([Alert("new", "New", "Message")], state, now)
        self.assertIn("new", state["sent"])
        self.assertNotIn("old", state["sent"])

    def test_notify_telegram_sends_to_configured_chat(self) -> None:
        sent: dict[str, str] = {}

        class FakeAPI:
            def __init__(self, token: str) -> None:
                self.token = token

            def send_message(self, chat_id: str, text: str) -> None:
                sent["chat"] = chat_id
                sent["text"] = text

        with patch.dict(
            os.environ,
            {"OURA_TELEGRAM_TOKEN": "token", "OURA_TELEGRAM_CHAT_ID": "42"},
        ):
            with patch("oura_copilot.daemon.TelegramAPI", FakeAPI):
                self.assertTrue(notify_telegram(Alert("k", "Заголовок", "Текст")))
        self.assertEqual(sent["chat"], "42")
        self.assertIn("Заголовок", sent["text"])
        self.assertIn("Текст", sent["text"])

    def test_notify_telegram_respects_opt_out(self) -> None:
        with patch.dict(os.environ, {"OURA_DAEMON_TELEGRAM": "0"}):
            self.assertFalse(notify_telegram(Alert("k", "T", "M")))

    def test_tick_dry_run_does_not_write_state(self) -> None:
        self.store.upsert_documents(
            "ring_battery_level",
            [{"timestamp": local_now().isoformat(), "level": 10, "charging": False}],
        )
        alerts = tick(
            self.store,
            notify=False,
            dry_run=True,
            state_path=self.state_path,
        )
        self.assertTrue(alerts)
        self.assertFalse(self.state_path.exists())

    def test_tick_writes_state(self) -> None:
        self.store.upsert_documents(
            "ring_battery_level",
            [{"timestamp": local_now().isoformat(), "level": 10, "charging": False}],
        )
        tick(
            self.store,
            notify=False,
            dry_run=False,
            state_path=self.state_path,
        )
        self.assertTrue(self.state_path.exists())
        payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertIn("battery-low", payload["sent"])
        self.assertIn("Oura Daemon", status_text(self.state_path))


if __name__ == "__main__":
    unittest.main()
