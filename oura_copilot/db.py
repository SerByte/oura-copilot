from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .config import db_path, ensure_parent
from .util import iso_now


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS documents (
    endpoint TEXT NOT NULL,
    id TEXT NOT NULL,
    day TEXT,
    data TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (endpoint, id)
);

CREATE INDEX IF NOT EXISTS idx_documents_endpoint_day
    ON documents(endpoint, day);
CREATE INDEX IF NOT EXISTS idx_documents_day
    ON documents(day);

CREATE TABLE IF NOT EXISTS sync_state (
    endpoint TEXT PRIMARY KEY,
    last_synced_at TEXT NOT NULL,
    last_end TEXT,
    documents INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE VIEW IF NOT EXISTS v_daily_sleep AS
SELECT
    day,
    id,
    json_extract(data, '$.score') AS score,
    json_extract(data, '$.contributors.total_sleep') AS total_sleep,
    json_extract(data, '$.contributors.deep_sleep') AS deep_sleep,
    json_extract(data, '$.contributors.rem_sleep') AS rem_sleep,
    json_extract(data, '$.contributors.efficiency') AS efficiency,
    json_extract(data, '$.contributors.restfulness') AS restfulness,
    json_extract(data, '$.contributors.latency') AS latency,
    json_extract(data, '$.contributors.timing') AS timing,
    data
FROM documents
WHERE endpoint = 'daily_sleep';

CREATE VIEW IF NOT EXISTS v_daily_readiness AS
SELECT
    day,
    id,
    json_extract(data, '$.score') AS score,
    json_extract(data, '$.temperature_deviation') AS temperature_deviation,
    json_extract(data, '$.temperature_trend_deviation') AS temperature_trend_deviation,
    json_extract(data, '$.contributors.hrv_balance') AS hrv_balance,
    json_extract(data, '$.contributors.resting_heart_rate') AS resting_heart_rate,
    json_extract(data, '$.contributors.sleep_balance') AS sleep_balance,
    json_extract(data, '$.contributors.sleep_regularity') AS sleep_regularity,
    json_extract(data, '$.contributors.previous_night') AS previous_night,
    json_extract(data, '$.contributors.previous_day_activity') AS previous_day_activity,
    json_extract(data, '$.contributors.activity_balance') AS activity_balance,
    json_extract(data, '$.contributors.body_temperature') AS body_temperature,
    json_extract(data, '$.contributors.recovery_index') AS recovery_index,
    data
FROM documents
WHERE endpoint = 'daily_readiness';

CREATE VIEW IF NOT EXISTS v_daily_activity AS
SELECT
    day,
    id,
    json_extract(data, '$.score') AS score,
    json_extract(data, '$.steps') AS steps,
    json_extract(data, '$.active_calories') AS active_calories,
    json_extract(data, '$.total_calories') AS total_calories,
    json_extract(data, '$.equivalent_walking_distance') AS equivalent_walking_distance,
    json_extract(data, '$.high_activity_time') AS high_activity_time,
    json_extract(data, '$.medium_activity_time') AS medium_activity_time,
    json_extract(data, '$.low_activity_time') AS low_activity_time,
    json_extract(data, '$.sedentary_time') AS sedentary_time,
    json_extract(data, '$.resting_time') AS resting_time,
    json_extract(data, '$.inactivity_alerts') AS inactivity_alerts,
    data
FROM documents
WHERE endpoint = 'daily_activity';

CREATE VIEW IF NOT EXISTS v_sleep AS
SELECT
    day,
    id,
    json_extract(data, '$.bedtime_start') AS bedtime_start,
    json_extract(data, '$.bedtime_end') AS bedtime_end,
    json_extract(data, '$.total_sleep_duration') AS total_sleep_duration,
    json_extract(data, '$.deep_sleep_duration') AS deep_sleep_duration,
    json_extract(data, '$.rem_sleep_duration') AS rem_sleep_duration,
    json_extract(data, '$.light_sleep_duration') AS light_sleep_duration,
    json_extract(data, '$.awake_time') AS awake_time,
    json_extract(data, '$.efficiency') AS efficiency,
    json_extract(data, '$.latency') AS latency,
    json_extract(data, '$.average_hrv') AS average_hrv,
    json_extract(data, '$.average_heart_rate') AS average_heart_rate,
    json_extract(data, '$.lowest_heart_rate') AS lowest_heart_rate,
    json_extract(data, '$.average_breath') AS average_breath,
    json_extract(data, '$.type') AS type,
    data
FROM documents
WHERE endpoint = 'sleep';

CREATE VIEW IF NOT EXISTS v_daily AS
WITH days(day) AS (
    SELECT day FROM documents
    WHERE day IS NOT NULL AND endpoint IN (
        'daily_sleep', 'daily_readiness', 'daily_activity', 'sleep',
        'daily_stress', 'daily_spo2', 'sleep_time', 'daily_resilience',
        'daily_cardiovascular_age', 'vO2_max'
    )
    UNION
    SELECT day FROM documents
    WHERE day IS NOT NULL AND endpoint IN (
        'daily_sleep', 'daily_readiness', 'daily_activity', 'sleep'
    )
)
SELECT
    d.day,
    (SELECT json_extract(data, '$.score') FROM documents
     WHERE endpoint = 'daily_sleep' AND day = d.day LIMIT 1) AS sleep_score,
    (SELECT json_extract(data, '$.score') FROM documents
     WHERE endpoint = 'daily_readiness' AND day = d.day LIMIT 1) AS readiness_score,
    (SELECT json_extract(data, '$.score') FROM documents
     WHERE endpoint = 'daily_activity' AND day = d.day LIMIT 1) AS activity_score,
    (SELECT json_extract(data, '$.temperature_deviation') FROM documents
     WHERE endpoint = 'daily_readiness' AND day = d.day LIMIT 1) AS temperature_deviation,
    (SELECT json_extract(data, '$.steps') FROM documents
     WHERE endpoint = 'daily_activity' AND day = d.day LIMIT 1) AS steps,
    (SELECT json_extract(data, '$.active_calories') FROM documents
     WHERE endpoint = 'daily_activity' AND day = d.day LIMIT 1) AS active_calories,
    (SELECT json_extract(data, '$.total_sleep_duration') FROM documents
     WHERE endpoint = 'sleep' AND day = d.day
     ORDER BY json_extract(data, '$.total_sleep_duration') DESC LIMIT 1) AS sleep_duration,
    (SELECT json_extract(data, '$.average_hrv') FROM documents
     WHERE endpoint = 'sleep' AND day = d.day
     ORDER BY json_extract(data, '$.total_sleep_duration') DESC LIMIT 1) AS hrv,
    (SELECT json_extract(data, '$.average_heart_rate') FROM documents
     WHERE endpoint = 'sleep' AND day = d.day
     ORDER BY json_extract(data, '$.total_sleep_duration') DESC LIMIT 1) AS heart_rate,
    (SELECT json_extract(data, '$.spo2_percentage.average') FROM documents
     WHERE endpoint = 'daily_spo2' AND day = d.day LIMIT 1) AS spo2,
    (SELECT json_extract(data, '$.stress_high') FROM documents
     WHERE endpoint = 'daily_stress' AND day = d.day LIMIT 1) AS stress_high,
    (SELECT json_extract(data, '$.recovery_high') FROM documents
     WHERE endpoint = 'daily_stress' AND day = d.day LIMIT 1) AS recovery_high
FROM days d
ORDER BY d.day;
"""


def _first_sql_keyword(sql: str) -> str:
    cleaned = sql.strip()
    while True:
        if cleaned.startswith("--"):
            newline = cleaned.find("\n")
            if newline == -1:
                return ""
            cleaned = cleaned[newline + 1 :].lstrip()
            continue
        if cleaned.startswith("/*"):
            end = cleaned.find("*/")
            if end == -1:
                return ""
            cleaned = cleaned[end + 2 :].lstrip()
            continue
        break
    match = re.match(r"([A-Za-z]+)", cleaned)
    return match.group(1).upper() if match else ""


class Store:
    def __init__(self, path: str | Path | None = None):
        raw_path = Path(path) if path is not None else db_path()
        if str(raw_path) == ":memory:":
            self.path = raw_path
            self.conn = sqlite3.connect(":memory:")
        else:
            self.path = raw_path.expanduser().resolve()
            ensure_parent(self.path)
            self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.execute("PRAGMA user_version=1")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------

    @staticmethod
    def _document_id(endpoint: str, document: dict[str, Any]) -> str | None:
        for key in ("id", "ring_id", "timestamp"):
            value = document.get(key)
            if value is not None:
                return str(value)
        if endpoint == "personal_info":
            return "me"
        if endpoint == "ring_battery_level":
            return None
        if endpoint == "heartrate":
            return None
        payload = json.dumps(document, ensure_ascii=False, sort_keys=True)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def _document_day(endpoint: str, document: dict[str, Any]) -> str | None:
        for key in ("day", "start_day", "end_day"):
            value = document.get(key)
            if value:
                return str(value)[:10]
        for key in ("timestamp", "start_datetime", "bedtime_start"):
            value = document.get(key)
            if value:
                return str(value)[:10]
        return None

    def upsert_documents(self, endpoint: str, documents: Iterable[dict[str, Any]]) -> int:
        fetched_at = iso_now()
        rows: list[tuple[str, str, str | None, str, str]] = []
        for document in documents:
            if not isinstance(document, dict):
                continue
            document_id = self._document_id(endpoint, document)
            if not document_id:
                continue
            rows.append(
                (
                    endpoint,
                    document_id,
                    self._document_day(endpoint, document),
                    json.dumps(document, ensure_ascii=False),
                    fetched_at,
                )
            )
        if not rows:
            return 0
        with self.conn:
            self.conn.executemany(
                """
                INSERT INTO documents(endpoint, id, day, data, fetched_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(endpoint, id) DO UPDATE SET
                    day = excluded.day,
                    data = excluded.data,
                    fetched_at = excluded.fetched_at
                """,
                rows,
            )
        return len(rows)

    def delete_endpoint(self, endpoint: str) -> int:
        with self.conn:
            cursor = self.conn.execute(
                "DELETE FROM documents WHERE endpoint = ?", (endpoint,)
            )
        return cursor.rowcount

    def delete_document(self, endpoint: str, document_id: str) -> bool:
        with self.conn:
            cursor = self.conn.execute(
                "DELETE FROM documents WHERE endpoint = ? AND id = ?",
                (endpoint, document_id),
            )
        return cursor.rowcount > 0

    def documents_for(self, endpoint: str, since: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT data FROM documents WHERE endpoint = ?"
        params: list[Any] = [endpoint]
        if since:
            sql += " AND day >= ?"
            params.append(since)
        sql += " ORDER BY day, fetched_at"
        return [json.loads(row["data"]) for row in self.conn.execute(sql, params)]

    def series(self, endpoint: str, since: str | None = None) -> dict[str, dict[str, Any]]:
        """Latest document per day for an endpoint."""
        sql = "SELECT day, data FROM documents WHERE endpoint = ? AND day IS NOT NULL"
        params: list[Any] = [endpoint]
        if since:
            sql += " AND day >= ?"
            params.append(since)
        sql += " ORDER BY day, fetched_at"
        result: dict[str, dict[str, Any]] = {}
        for row in self.conn.execute(sql, params):
            result[str(row["day"])] = json.loads(row["data"])
        return result

    def latest(self, endpoint: str, day: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT data FROM documents WHERE endpoint = ?"
        params: list[Any] = [endpoint]
        if day:
            sql += " AND day = ?"
            params.append(day)
        sql += " ORDER BY day DESC, fetched_at DESC"
        return [json.loads(row["data"]) for row in self.conn.execute(sql, params)]

    def latest_document(self, endpoint: str) -> dict[str, Any] | None:
        documents = self.latest(endpoint)
        return documents[0] if documents else None

    def latest_day(self) -> str | None:
        row = self.conn.execute(
            """
            SELECT MAX(day) FROM documents
            WHERE day IS NOT NULL AND endpoint IN (
                'daily_sleep', 'daily_readiness', 'daily_activity', 'sleep'
            )
            """
        ).fetchone()
        return str(row[0]) if row and row[0] else None

    # ------------------------------------------------------------------
    # Sync state and stats
    # ------------------------------------------------------------------

    def get_sync_state(self, endpoint: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM sync_state WHERE endpoint = ?", (endpoint,)
        ).fetchone()
        return dict(row) if row else None

    def set_sync_state(
        self, endpoint: str, last_end: str | None, document_count: int
    ) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO sync_state(endpoint, last_synced_at, last_end, documents)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(endpoint) DO UPDATE SET
                    last_synced_at = excluded.last_synced_at,
                    last_end = excluded.last_end,
                    documents = excluded.documents
                """,
                (endpoint, iso_now(), last_end, document_count),
            )

    def counts(self) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT endpoint, COUNT(*) AS count FROM documents GROUP BY endpoint ORDER BY endpoint"
        )
        return {str(row["endpoint"]): int(row["count"]) for row in rows}

    def sync_states(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM sync_state ORDER BY endpoint"
        )
        return [dict(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT MIN(day), MAX(day) FROM documents WHERE day IS NOT NULL"
        ).fetchone()
        last_sync = self.conn.execute(
            "SELECT MAX(last_synced_at) FROM sync_state"
        ).fetchone()
        return {
            "path": str(self.path),
            "documents": sum(self.counts().values()),
            "counts": self.counts(),
            "first_day": row[0] if row else None,
            "last_day": row[1] if row else None,
            "last_sync": last_sync[0] if last_sync else None,
        }

    # ------------------------------------------------------------------
    # Read-only SQL
    # ------------------------------------------------------------------

    def query(self, sql: str, limit: int = 200) -> tuple[list[str], list[sqlite3.Row]]:
        keyword = _first_sql_keyword(sql)
        if keyword not in {"SELECT", "WITH", "EXPLAIN"}:
            raise ValueError("Разрешены только SELECT / WITH / EXPLAIN запросы")
        if str(self.path) == ":memory:":
            connection = self.conn
            connection.row_factory = sqlite3.Row
        else:
            connection = sqlite3.connect(
                f"{self.path.as_uri()}?mode=ro", uri=True
            )
            connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA query_only=ON")
            cursor = connection.execute(sql)
            columns = [description[0] for description in cursor.description or []]
            rows = cursor.fetchmany(max(1, min(int(limit), 1000)))
            return columns, rows
        finally:
            if connection is not self.conn:
                connection.close()
