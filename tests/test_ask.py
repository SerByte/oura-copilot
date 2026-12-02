from __future__ import annotations

import os
import unittest

from oura_copilot.ask import answer_question, ask_context, ask_markdown, ask_prompt
from oura_copilot.db import Store

from .fixtures import seed_store


class AskTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["OURA_LANG"] = "ru"
        self.store = Store(":memory:")
        seed_store(self.store)

    def tearDown(self) -> None:
        self.store.close()
        os.environ.pop("OURA_LANG", None)

    def test_english_prompt(self) -> None:
        os.environ["OURA_LANG"] = "en"
        prompt = ask_prompt("how did I sleep?", "Sleep: 88")
        self.assertIn("Answer the user's question in English", prompt)
        self.assertIn("Sleep: 88", prompt)

    def test_context_contains_daily_data(self) -> None:
        context = ask_context(self.store)
        self.assertIn("Сегодня", context)
        self.assertIn("Радар", context)
        self.assertIn("План дня", context)
        self.assertLess(len(context), 20_000)

    def test_prompt_contains_question_and_data(self) -> None:
        prompt = ask_prompt("как я спал?", "Сон: 88")
        self.assertIn("как я спал?", prompt)
        self.assertIn("Сон: 88", prompt)
        self.assertIn("не ставь диагнозы", prompt.lower())

    def test_llm_answer(self) -> None:
        captured = {}

        def runner(prompt: str) -> str:
            captured["prompt"] = prompt
            return "Ты спал хорошо, но данных мало."

        answer, used_llm = answer_question(
            self.store, "как я спал?", llm_runner=runner
        )
        self.assertTrue(used_llm)
        self.assertIn("спал хорошо", answer)
        self.assertIn("как я спал?", captured["prompt"])

    def test_fallback(self) -> None:
        answer, used_llm = answer_question(
            self.store, "как я спал?", llm_runner=lambda _: None
        )
        self.assertFalse(used_llm)
        self.assertIn("модель", answer.lower())

    def test_markdown(self) -> None:
        text = ask_markdown(
            self.store, "что мне делать?", llm_runner=lambda _: "Ответ модели."
        )
        self.assertIn("Oura Ask", text)
        self.assertIn("Не медицинская", text)


if __name__ == "__main__":
    unittest.main()
