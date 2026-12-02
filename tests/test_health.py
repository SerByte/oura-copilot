from __future__ import annotations

import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path

from oura_copilot.db import Store
from oura_copilot.health import health_markdown, import_health, ingest_health_day
from oura_copilot.report import today_summary
from oura_copilot.util import local_today


EXPORT = """<?xml version="1.0" encoding="UTF-8"?>
<HealthData locale="en_IE">
  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="iPhone" unit="count" value="5000" startDate="2026-11-09 08:00:00 +0000" endDate="2026-11-09 09:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Apple Watch" unit="count" value="7000" startDate="2026-11-09 08:00:00 +0000" endDate="2026-11-09 09:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierDistanceWalkingRunning" sourceName="Apple Watch" unit="km" value="5.2" startDate="2026-11-09 08:00:00 +0000" endDate="2026-11-09 09:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierActiveEnergyBurned" sourceName="Apple Watch" unit="kcal" value="300" startDate="2026-11-09 08:00:00 +0000" endDate="2026-11-09 09:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierAppleExerciseTime" sourceName="Apple Watch" unit="min" value="30" startDate="2026-11-09 08:00:00 +0000" endDate="2026-11-09 09:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="Oura" unit="count/min" value="200" startDate="2026-11-09 10:00:00 +0000" endDate="2026-11-09 10:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="Apple Watch" unit="count/min" value="70" startDate="2026-11-09 11:00:00 +0000" endDate="2026-11-09 11:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="Apple Watch" unit="count/min" value="80" startDate="2026-11-09 12:00:00 +0000" endDate="2026-11-09 12:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierRestingHeartRate" sourceName="Apple Watch" unit="count/min" value="55" startDate="2026-11-09 12:00:00 +0000" endDate="2026-11-09 12:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierHeartRateVariabilitySDNN" sourceName="Apple Watch" unit="ms" value="42" startDate="2026-11-09 12:00:00 +0000" endDate="2026-11-09 12:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierOxygenSaturation" sourceName="Apple Watch" unit="%" value="0.965" startDate="2026-11-09 12:00:00 +0000" endDate="2026-11-09 12:00:00 +0000"/>
  <Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Apple Watch" value="HKCategoryValueSleepAnalysisAsleepCore" startDate="2026-11-08 23:00:00 +0000" endDate="2026-11-09 06:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierBodyMass" sourceName="iPhone" unit="kg" value="80" startDate="2026-11-09 08:00:00 +0000" endDate="2026-11-09 08:00:00 +0000"/>
  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="iPhone" unit="count" value="3000" startDate="2026-11-10 08:00:00 +0000" endDate="2026-11-10 09:00:00 +0000"/>
  <Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Apple Watch" value="HKCategoryValueSleepAnalysisAsleepDeep" startDate="2026-11-09 23:00:00 +0000" endDate="2026-11-10 05:00:00 +0000"/>
  <Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Oura" value="HKCategoryValueSleepAnalysisAsleep" startDate="2026-11-09 22:00:00 +0000" endDate="2026-11-10 06:00:00 +0000"/>
  <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30" durationUnit="min" totalEnergyBurned="300" totalEnergyBurnedUnit="kcal" totalDistance="5" totalDistanceUnit="km" startDate="2026-11-09 18:00:00 +0000" endDate="2026-11-09 18:30:00 +0000" sourceName="Apple Watch"/>
</HealthData>
"""


def _local_day(value: str) -> str:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S %z").astimezone().date().isoformat()


class HealthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.path = Path(self.tempdir.name) / "export.xml"
        self.path.write_text(EXPORT, encoding="utf-8")
        self.store = Store(":memory:")

    def tearDown(self) -> None:
        self.store.close()
        self.tempdir.cleanup()

    def test_import_aggregates_days(self) -> None:
        result = import_health(self.path, self.store)
        self.assertEqual(result.days, 2)
        self.assertEqual(result.workouts, 1)
        self.assertEqual(result.skipped, 1)
        self.assertGreaterEqual(result.records, 14)

        day = _local_day("2026-11-09 08:00:00 +0000")
        document = self.store.latest("health_daily", day)[0]
        self.assertEqual(document["steps"], 7000)
        self.assertEqual(document["steps_source"], "Apple Watch")
        self.assertAlmostEqual(document["distance_km"], 5.2)
        self.assertEqual(document["exercise_min"], 30)
        self.assertEqual(document["hr_avg"], 75)
        self.assertEqual(document["hr_min"], 70)
        self.assertEqual(document["hr_max"], 80)
        self.assertEqual(document["resting_hr"], 55)
        self.assertEqual(document["hrv_sdnn"], 42)
        self.assertAlmostEqual(document["spo2"], 96.5)

        sleep_day = _local_day("2026-11-09 06:00:00 +0000")
        sleep_document = self.store.latest("health_daily", sleep_day)[0]
        self.assertAlmostEqual(sleep_document["sleep_hours"], 7.0)

        workouts = self.store.documents_for("health_workout")
        self.assertEqual(len(workouts), 1)
        self.assertEqual(workouts[0]["type"], "Running")
        self.assertAlmostEqual(workouts[0]["distance_km"], 5.0)

    def test_import_zip(self) -> None:
        archive_path = Path(self.tempdir.name) / "export.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("apple_health_export/export.xml", EXPORT)
        result = import_health(archive_path, self.store)
        self.assertEqual(result.days, 2)

    def test_replace_removes_stale_days(self) -> None:
        import_health(self.path, self.store)
        minimal = (
            '<HealthData><Record type="HKQuantityTypeIdentifierStepCount" '
            'sourceName="iPhone" unit="count" value="100" '
            'startDate="2026-11-11 08:00:00 +0000" '
            'endDate="2026-11-11 09:00:00 +0000"/></HealthData>'
        )
        minimal_path = Path(self.tempdir.name) / "minimal.xml"
        minimal_path.write_text(minimal, encoding="utf-8")
        result = import_health(minimal_path, self.store, replace=True)
        self.assertEqual(result.days, 1)
        self.assertEqual(len(self.store.documents_for("health_daily")), 1)
        self.assertEqual(self.store.documents_for("health_workout"), [])

    def test_ingest_merges_partial_day(self) -> None:
        day = _local_day("2026-11-09 08:00:00 +0000")
        import_health(self.path, self.store)
        document = ingest_health_day(
            self.store,
            {"day": day, "steps": 12345, "spo2": 0.97, "source": "Shortcut"},
        )
        self.assertEqual(document["steps"], 12345)
        self.assertAlmostEqual(document["spo2"], 97.0)
        self.assertEqual(document["sleep_hours"], 7.0)
        self.assertIn("Shortcut", document["sources"])
        self.assertIn("Apple Watch", document["sources"])

        with self.assertRaises(ValueError):
            ingest_health_day(self.store, {"day": day, "steps": -5})

    def test_today_and_health_markdown(self) -> None:
        import_health(self.path, self.store)
        day = _local_day("2026-11-09 08:00:00 +0000")
        text = today_summary(self.store, day=day)
        self.assertIn("Apple Health", text)
        self.assertIn("7 000 шагов", text)
        self.assertIn("7 ч 00 мин", text)

        window = (local_today() - datetime.strptime(day, "%Y-%m-%d").date()).days + 1
        markdown = health_markdown(self.store, days=window)
        self.assertIn("Apple Health", markdown)
        self.assertIn("7 000", markdown)
        self.assertIn("Тренировок: 1", markdown)


if __name__ == "__main__":
    unittest.main()
