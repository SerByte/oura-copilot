from __future__ import annotations

from datetime import timedelta

from oura_copilot.db import Store
from oura_copilot.util import local_today


def seed_store(store: Store, days: int = 8) -> None:
    today = local_today()
    sleep_scores = [72, 78, 75, 81, 69, 84, 80, 77]
    readiness_scores = [68, 74, 70, 79, 65, 82, 78, 73]
    activity_scores = [60, 72, 68, 80, 55, 85, 76, 70]
    hrv_values = [38, 42, 40, 46, 36, 48, 45, 41]
    temperatures = [0.1, 0.0, 0.2, -0.1, 0.6, 0.0, 0.1, 0.2]
    steps_values = [5000, 7000, 6500, 9000, 3000, 10000, 8000, 6000]
    durations = [25200, 27000, 26100, 28800, 23400, 29700, 27900, 26400]
    deep_values = [3600, 4200, 3900, 4500, 3300, 4800, 4400, 4000]
    rem_values = [4800, 5400, 5100, 5700, 4500, 6000, 5600, 5200]
    efficiencies = [88, 91, 89, 93, 85, 94, 92, 90]
    latencies = [600, 480, 540, 420, 900, 360, 480, 600]
    bedtimes = ["22:50", "23:10", "23:30", "22:40", "00:10", "22:30", "23:00", "23:20"]

    for index in range(days):
        day_date = today - timedelta(days=days - 1 - index)
        day = day_date.isoformat()
        slot = index % len(sleep_scores)
        sleep_score = sleep_scores[slot]
        readiness_score = readiness_scores[slot]
        activity_score = activity_scores[slot]
        hrv = hrv_values[slot]
        temperature = temperatures[slot]
        steps = steps_values[slot]
        duration = durations[slot]
        deep = deep_values[slot]
        rem = rem_values[slot]
        efficiency = efficiencies[slot]
        latency = latencies[slot]
        bedtime = bedtimes[slot]

        store.upsert_documents(
            "daily_sleep",
            [
                {
                    "id": f"daily-sleep-{day}",
                    "day": day,
                    "score": sleep_score,
                    "contributors": {
                        "total_sleep": 75,
                        "deep_sleep": 80,
                        "rem_sleep": 85,
                        "efficiency": 88,
                        "restfulness": 78,
                        "latency": 82,
                        "timing": 76,
                    },
                }
            ],
        )
        store.upsert_documents(
            "daily_readiness",
            [
                {
                    "id": f"daily-readiness-{day}",
                    "day": day,
                    "score": readiness_score,
                    "temperature_deviation": temperature,
                    "temperature_trend_deviation": 0.05,
                    "contributors": {
                        "hrv_balance": 70,
                        "resting_heart_rate": 80,
                        "sleep_balance": 75,
                        "sleep_regularity": 78,
                        "previous_night": 82,
                        "previous_day_activity": 77,
                        "activity_balance": 74,
                        "body_temperature": 90,
                        "recovery_index": 72,
                    },
                }
            ],
        )
        store.upsert_documents(
            "daily_activity",
            [
                {
                    "id": f"daily-activity-{day}",
                    "day": day,
                    "score": activity_score,
                    "steps": steps,
                    "active_calories": 350 + index * 20,
                }
            ],
        )
        store.upsert_documents(
            "sleep",
            [
                {
                    "id": f"sleep-period-{day}",
                    "day": day,
                    "bedtime_start": f"{day}T{bedtime}:00+03:00",
                    "bedtime_end": f"{day}T07:00:00+03:00",
                    "total_sleep_duration": duration,
                    "deep_sleep_duration": deep,
                    "rem_sleep_duration": rem,
                    "efficiency": efficiency,
                    "latency": latency,
                    "average_hrv": hrv,
                    "average_heart_rate": 58,
                    "lowest_heart_rate": 52,
                    "type": "long_sleep",
                }
            ],
        )
        store.upsert_documents(
            "daily_stress",
            [
                {
                    "id": f"daily-stress-{day}",
                    "day": day,
                    "stress_high": 3600,
                    "recovery_high": 7200,
                    "day_summary": "normal",
                }
            ],
        )
        store.upsert_documents(
            "daily_spo2",
            [
                {
                    "id": f"daily-spo2-{day}",
                    "day": day,
                    "spo2_percentage": {"average": 96.2},
                    "breathing_disturbance_index": 2,
                }
            ],
        )
        store.upsert_documents(
            "sleep_time",
            [
                {
                    "id": f"sleep-time-{day}",
                    "day": day,
                    "optimal_bedtime": {
                        "day_tz": 10800,
                        "start_offset": 83400,
                        "end_offset": 87000,
                    },
                    "recommendation": "follow_optimal_bedtime",
                    "status": "optimal_found",
                }
            ],
        )

    store.upsert_documents(
        "daily_cardiovascular_age",
        [
            {
                "id": "cardio-1",
                "day": (today - timedelta(days=1)).isoformat(),
                "vascular_age": 34,
                "pulse_wave_velocity": 6.2,
            }
        ],
    )
    store.upsert_documents(
        "vo2_max",
        [{"id": "vo2-1", "day": (today - timedelta(days=1)).isoformat(), "vo2_max": 42}],
    )
    store.upsert_documents(
        "ring_battery_level",
        [
            {
                "timestamp": f"{today.isoformat()}T08:00:00+03:00",
                "level": 68,
                "charging": False,
            }
        ],
    )
    store.upsert_documents(
        "workout",
        [
            {
                "id": "workout-1",
                "day": (today - timedelta(days=2)).isoformat(),
                "activity": "running",
                "start_datetime": f"{(today - timedelta(days=2)).isoformat()}T18:00:00+03:00",
                "end_datetime": f"{(today - timedelta(days=2)).isoformat()}T18:40:00+03:00",
                "calories": 400,
            }
        ],
    )
    store.upsert_documents(
        "tag",
        [
            {
                "id": "tag-1",
                "day": (today - timedelta(days=1)).isoformat(),
                "tags": ["coffee"],
            }
        ],
    )
    store.upsert_documents(
        "enhanced_tag",
        [
            {
                "id": "enhanced-tag-1",
                "start_day": (today - timedelta(days=2)).isoformat(),
                "custom_name": "late dinner",
            }
        ],
    )
