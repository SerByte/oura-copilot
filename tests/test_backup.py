from __future__ import annotations

import csv
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oura_copilot.backup import (
    create_backup,
    export_documents,
    prune_backups,
)
from oura_copilot.db import Store

from .fixtures import seed_store


class BackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "oura.db"
        self.env = patch.dict(
            os.environ,
            {"OURA_COPILOT_DB": str(self.db)},
            clear=False,
        )
        self.env.start()
        with Store() as store:
            seed_store(store)

    def tearDown(self) -> None:
        self.env.stop()
        self.temp.cleanup()

    def test_backup_copies_database(self) -> None:
        target_dir = self.root / "backups"
        path = create_backup(destination=target_dir, keep=5)
        self.assertTrue(path.exists())
        self.assertTrue(path.name.startswith("oura-"))
        with sqlite3.connect(path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        self.assertGreater(count, 0)

    def test_prune_keeps_newest(self) -> None:
        directory = self.root / "backups"
        directory.mkdir()
        for index in range(5):
            (directory / f"oura-2026010{index + 1}-000000.db").write_text("x")
        removed = prune_backups(directory, keep=2)
        self.assertEqual(len(removed), 3)
        remaining = sorted(path.name for path in directory.glob("oura-*.db"))
        self.assertEqual(
            remaining,
            ["oura-20260104-000000.db", "oura-20260105-000000.db"],
        )

    def test_export_csv(self) -> None:
        out = self.root / "export"
        paths = export_documents(out, endpoint="daily_sleep", fmt="csv")
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0].name, "daily_sleep.csv")
        with paths[0].open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertGreater(len(rows), 0)
        self.assertIn("score", rows[0])

    def test_export_jsonl(self) -> None:
        out = self.root / "export"
        paths = export_documents(out, endpoint="daily_readiness", fmt="jsonl")
        self.assertEqual(paths[0].name, "daily_readiness.jsonl")
        lines = paths[0].read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(lines), 0)
        self.assertIn('"score"', lines[0])


if __name__ == "__main__":
    unittest.main()
