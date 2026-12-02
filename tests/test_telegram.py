from __future__ import annotations

import json
import os
import tempfile
import unittest
import zlib
from datetime import timedelta
from pathlib import Path
from unittest import mock

from oura_copilot.db import Store
from oura_copilot.experiments import start_experiment
from oura_copilot.telegram import (
    WIDGET_HTML,
    _process_callback,
    _process_message,
    _process_widget,
    handle_command,
    handle_widget_query,
    split_message,
    telegram_text,
    widget_caption,
    widget_payload,
    widget_state,
)
from oura_copilot.util import local_today

from .fixtures import seed_store


class TelegramCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store(":memory:")
        today = local_today()
        self.store.upsert_documents(
            "daily_readiness",
            [
                {
                    "id": (today - timedelta(days=offset)).isoformat(),
                    "day": (today - timedelta(days=offset)).isoformat(),
                    "score": 80 - offset,
                }
                for offset in range(7)
            ],
        )
        self.store.upsert_documents(
            "daily_sleep",
            [
                {
                    "id": (today - timedelta(days=offset)).isoformat(),
                    "day": (today - timedelta(days=offset)).isoformat(),
                    "score": 78 - offset,
                }
                for offset in range(7)
            ],
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_help_and_start(self) -> None:
        self.assertIn("/today", handle_command(self.store, "/help"))
        self.assertIn("/radar", handle_command(self.store, "/start"))
        self.assertIn("Неизвестная команда", handle_command(self.store, "/nope"))
        self.assertIn("Не понял", handle_command(self.store, "привет"))

    def test_today_week_radar_forecast(self) -> None:
        self.assertIn("Oura", handle_command(self.store, "/today"))
        self.assertIn("Oura", handle_command(self.store, "/week 7"))
        self.assertIn("Неделя", handle_command(self.store, "/weekly 7"))
        self.assertIn("выздоровление", handle_command(self.store, "/sick"))
        self.assertIn("Радар", handle_command(self.store, "/radar 7"))
        self.assertIn("Цифровой двойник", handle_command(self.store, "/forecast 23:00 07:00"))
        self.assertIn("Гипнограмма", handle_command(self.store, "/sleep"))
        self.assertIn("Пульс", handle_command(self.store, "/pulse 12"))

    def test_tag_and_tags(self) -> None:
        reply = handle_command(self.store, "/tag кофеин 2 чашки")
        self.assertIn("кофеин", reply)
        self.assertIn("кофеин", handle_command(self.store, "/tags 7"))
        self.assertIn("Формат", handle_command(self.store, "/tag"))

    def test_experiment_commands(self) -> None:
        document = start_experiment(
            self.store,
            "без кофе",
            days=7,
            start_day=(local_today() - timedelta(days=3)).isoformat(),
        )
        self.assertIn("без кофе", handle_command(self.store, "/experiments"))
        self.assertIn("без кофе", handle_command(self.store, f"/experiment {document['id']}"))
        self.assertIn("соблюдено", handle_command(self.store, "/done без кофе"))
        self.assertIn("пропущено", handle_command(self.store, "/skip без кофе"))
        self.assertIn("Ошибка", handle_command(self.store, "/done нет такого"))

    def test_health_and_brief(self) -> None:
        self.assertIn("Apple Health", handle_command(self.store, "/health 7"))
        self.assertIn("Ночь:", handle_command(self.store, "/brief"))

    def test_compact_hypnogram(self) -> None:
        from oura_copilot.telegram import _compact_hypnogram

        compact = _compact_hypnogram(
            {
                "total_min": 20,
                "segments": [[4, 0, 10], [3, 10, 5], [1, 15, 5]],
            }
        )
        self.assertEqual(compact, "ddla")
        self.assertEqual(_compact_hypnogram(None), "")

    def test_split_message(self) -> None:
        chunks = split_message("a\n" * 5000, limit=100)
        self.assertTrue(all(len(chunk) <= 100 for chunk in chunks))
        self.assertGreater(len(chunks), 1)

    def test_telegram_text_strips_markdown(self) -> None:
        text = telegram_text("**Жирный** | таблица |\n|---|\n`код`")
        self.assertNotIn("**", text)
        self.assertNotIn("|---", text)
        self.assertIn("Жирный", text)


class FakeAPI:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def _record(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))

    def send_chat_action(self, *args, **kwargs):
        self._record("send_chat_action", *args, **kwargs)

    def send_rich_message(self, *args, **kwargs):
        self._record("send_rich_message", *args, **kwargs)

    def send_message(self, *args, **kwargs):
        self._record("send_message", *args, **kwargs)

    def send_rich_draft(self, *args, **kwargs):
        self._record("send_rich_draft", *args, **kwargs)

    def send_widget(self, *args, **kwargs):
        self._record("send_widget", *args, **kwargs)

    def answer_callback_query(self, *args, **kwargs):
        self._record("answer_callback_query", *args, **kwargs)

    def answer_widget_query(self, *args, **kwargs):
        self._record("answer_widget_query", *args, **kwargs)

    def edit_message_widget_data(self, *args, **kwargs):
        self._record("edit_message_widget_data", *args, **kwargs)

    def edit_rich_message(self, *args, **kwargs):
        self._record("edit_rich_message", *args, **kwargs)


class TelegramTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        os.environ["OURA_COPILOT_DB"] = str(Path(self.tempdir.name) / "oura.db")
        os.environ["OURA_COPILOT_STORAGE"] = "file"
        with Store() as store:
            seed_store(store)
        self.api = FakeAPI()
        self.weather = mock.patch("oura_copilot.server._weather", return_value=None)
        self.weather.start()

    def tearDown(self) -> None:
        self.weather.stop()
        os.environ.pop("OURA_COPILOT_DB", None)
        os.environ.pop("OURA_COPILOT_STORAGE", None)
        self.tempdir.cleanup()

    def test_widget_limits_and_markup(self) -> None:
        raw = WIDGET_HTML.encode("utf-8")
        self.assertLessEqual(len(raw), 32768)
        self.assertLessEqual(len(zlib.compress(raw, 9)), 4096)
        self.assertIn("TelegramWidget", WIDGET_HTML)
        self.assertIn("chatDataChanged", WIDGET_HTML)
        self.assertIn("data-q", WIDGET_HTML)

    def test_widget_state_is_compact(self) -> None:
        with Store() as store:
            state = widget_state(store)
        payload = widget_payload(state)
        self.assertEqual(state["view"], "main")
        self.assertLessEqual(len(payload.encode("utf-8")), 1024)
        self.assertIn("readiness", widget_caption(state))

    def test_widget_query_views(self) -> None:
        with Store() as store:
            answer, state = handle_widget_query(store, "view:radar")
        self.assertEqual(state["view"], "radar")
        self.assertEqual(json.loads(answer)["view"], "radar")
        self.assertLessEqual(len(answer.encode("utf-8")), 1024)

        with Store() as store:
            _, state = handle_widget_query(store, "refresh:week")
        self.assertEqual(state["view"], "week")

        with Store() as store:
            answer, state = handle_widget_query(store, "view:sleep")
        self.assertEqual(state["view"], "sleep")
        self.assertIn("hy", state)
        self.assertLessEqual(len(answer.encode("utf-8")), 1024)

    def test_process_message_widget_and_rich(self) -> None:
        _process_message(
            self.api,
            "123456789",
            {"chat": {"id": 123456789}, "text": "/widget"},
            42,
        )
        self.assertEqual(self.api.calls[-1][0], "send_widget")
        self.assertIn("OURA COPILOT", self.api.calls[-1][1][1])

        self.api.calls.clear()
        _process_message(
            self.api,
            "123456789",
            {"chat": {"id": 123456789}, "text": "/today"},
            43,
        )
        self.assertEqual(self.api.calls[-1][0], "send_rich_message")
        self.assertIn("Oura", self.api.calls[-1][1][1])

    def test_process_message_ask(self) -> None:
        with mock.patch(
            "oura_copilot.telegram.ask_markdown",
            return_value="# 🧠 Oura Ask\nОтвет по данным.",
        ):
            _process_message(
                self.api,
                "123456789",
                {"chat": {"id": 123456789}, "text": "/ask как я спал?"},
                45,
            )
        names = [call[0] for call in self.api.calls]
        self.assertIn("send_rich_draft", names)
        self.assertIn("send_rich_message", names)
        self.assertIn("Ответ по данным.", self.api.calls[-1][1][1])

    def test_process_message_wrapped_widget(self) -> None:
        _process_message(
            self.api,
            "123456789",
            {"chat": {"id": 123456789}, "text": "/wrapped 14"},
            44,
        )
        self.assertEqual(self.api.calls[-1][0], "send_widget")
        self.assertIn("OURA WRAPPED", self.api.calls[-1][1][1])
        self.assertIn("Oura Wrapped", self.api.calls[-1][1][3])

    def test_process_callback_ephemeral_in_group(self) -> None:
        _process_callback(
            self.api,
            "123456789",
            {
                "id": "cb-1",
                "data": "r:radar",
                "message": {"chat": {"id": 123456789, "type": "supergroup"}},
            },
        )
        self.assertEqual(self.api.calls[0][0], "answer_callback_query")
        rich_calls = [call for call in self.api.calls if call[0] == "send_rich_message"]
        self.assertTrue(rich_calls)
        self.assertEqual(
            rich_calls[-1][2]["ephemeral_message_parameters"],
            {"callback_query_id": "cb-1"},
        )

    def test_process_callback_edits_rich_in_private(self) -> None:
        _process_callback(
            self.api,
            "123456789",
            {
                "id": "cb-2",
                "from": {"id": 123456789},
                "data": "r:today",
                "message": {
                    "chat": {"id": 123456789, "type": "private"},
                    "message_id": 55,
                },
            },
        )
        edit_calls = [call for call in self.api.calls if call[0] == "edit_rich_message"]
        self.assertTrue(edit_calls)
        self.assertEqual(edit_calls[-1][1][1], 55)

    def test_process_widget_query(self) -> None:
        _process_widget(
            self.api,
            "123456789",
            {
                "id": "wq-1",
                "from": {"id": 123456789},
                "chat": {"id": 123456789},
                "message_id": 77,
                "data": "view:forecast",
            },
        )
        names = [call[0] for call in self.api.calls]
        self.assertIn("answer_widget_query", names)
        self.assertIn("edit_message_widget_data", names)
        answer = next(call for call in self.api.calls if call[0] == "answer_widget_query")
        self.assertEqual(json.loads(answer[2]["data"])["view"], "forecast")


if __name__ == "__main__":
    unittest.main()
