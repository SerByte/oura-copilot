from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from oura_copilot.db import Store
from oura_copilot.diary import diary_for_day, diary_markdown, write_diary
from oura_copilot.util import local_today

from .fixtures import seed_store


class DiaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.diary_dir = Path(self.tempdir.name) / "diary"
        os.environ["OURA_DIARY_DIR"] = str(self.diary_dir)
        os.environ["OURA_LANG"] = "ru"
        self.store = Store(":memory:")
        seed_store(self.store)

    def tearDown(self) -> None:
        self.store.close()
        os.environ.pop("OURA_DIARY_DIR", None)
        os.environ.pop("OURA_LANG", None)
        self.tempdir.cleanup()

    def test_markdown_sections(self) -> None:
        text = diary_markdown(self.store)
        self.assertIn("## Ночь", text)
        self.assertIn("## День", text)
        self.assertIn("## Радар", text)
        self.assertIn("## Прогноз", text)
        self.assertIn("## Мои заметки", text)
        self.assertIn("tags: [oura, diary]", text)

    def test_llm_narrative(self) -> None:
        text = diary_markdown(
            self.store,
            use_llm=True,
            llm_runner=lambda _prompt: "Тестовый дневник.",
        )
        self.assertIn("## Дневник", text)
        self.assertIn("Тестовый дневник.", text)

    def test_write_and_preserve_notes(self) -> None:
        day = local_today().isoformat()
        path = write_diary(diary_markdown(self.store), day)
        self.assertTrue(path.exists())
        with path.open("a", encoding="utf-8") as handle:
            handle.write("- купил кофе\n")
        write_diary(diary_markdown(self.store), day, path=path)
        text = path.read_text(encoding="utf-8")
        self.assertIn("- купил кофе", text)
        self.assertIn("## Мои заметки", text)

    def test_diary_for_day(self) -> None:
        path, markdown = diary_for_day(self.store)
        self.assertTrue(path.exists())
        self.assertIn("## Ночь", markdown)
        self.assertEqual(path.parent, self.diary_dir)


if __name__ == "__main__":
    unittest.main()
