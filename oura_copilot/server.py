from __future__ import annotations

import hmac
import json
import math
import os
import secrets
import socket
import struct
import sys
import threading
import time
import zlib
from pathlib import Path
from statistics import median
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .api import OuraAPIError, OuraAuthError
from .ask import answer_question
from .battery import battery_forecast
from .breakdown import build_breakdown, build_breakdown_trend
from .briefing import briefing_text, fetch_weather, strip_markdown
from .circadian import build_circadian
from .coach import build_plan
from .config import http_token_path
from .db import Store
from .diary import run_llm
from .experiments import METRICS as EXPERIMENT_METRICS
from .health import ingest_health_day
from .highlights import build_highlights
from .hypnogram import build_hypnogram
from .i18n import SUPPORTED, get_language, localize, localize_data, set_thread_language
from .insights import forecast_accuracy, project, radar, save_forecast_snapshot
from .pulse import build_pulse
from .report import build_daily_rows
from .syncer import build_client, sync_all
from .tags import add_tag, tags_by_day
from .util import iso_now, local_today, parse_iso_datetime


WEATHER_CACHE_SECONDS = 20 * 60
_weather_cache: tuple[float, dict[str, Any] | None] = (0.0, None)
_weather_lock = threading.Lock()


def load_or_create_token() -> str:
    override = os.environ.get("OURA_HTTP_TOKEN")
    if override and override.strip():
        return override.strip()
    path = http_token_path()
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return token


def _weather() -> dict[str, Any] | None:
    global _weather_cache
    now = time.time()
    with _weather_lock:
        cached_at, cached = _weather_cache
        if cached is not None and now - cached_at < WEATHER_CACHE_SECONDS:
            return cached
        value = fetch_weather(timeout=6)
        _weather_cache = (now, value)
        return value


def _clock(value: str | None) -> str | None:
    parsed = parse_iso_datetime(value)
    if parsed is None:
        return None
    return parsed.strftime("%H:%M")


def _round(value: Any, digits: int = 1) -> float | None:
    if isinstance(value, (int, float)):
        return round(float(value), digits)
    return None


def _chart_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "day": row.get("day"),
        "readiness": row.get("readiness_score"),
        "sleep": row.get("sleep_score"),
        "hrv": row.get("hrv"),
        "rhr": row.get("heart_rate"),
        "duration": round(float(row["sleep_duration"]) / 3600, 2)
        if isinstance(row.get("sleep_duration"), (int, float))
        else None,
        "steps": row.get("steps"),
    }


def summary_payload(store: Store, include_weather: bool = True) -> dict[str, Any]:
    rows = build_daily_rows(store, 30)
    current = next(
        (
            row
            for row in reversed(rows)
            if any(
                row.get(key) is not None
                for key in ("readiness_score", "sleep_score", "hrv", "sleep_duration")
            )
        ),
        None,
    )
    if current is None:
        return {
            "generated_at": iso_now(),
            "day": local_today().isoformat(),
            "empty": True,
        }

    day = str(current["day"])
    battery = store.latest_document("ring_battery_level") or {}
    battery_info = battery_forecast(store)
    health_document = next(
        (document for document in store.latest("health_daily", day)), {}
    )
    radar_result = radar(store, days=21)
    forecast = project(store)
    if not store.latest("forecast_snapshot", forecast.day):
        save_forecast_snapshot(store, forecast)
    coach = build_plan(store, day=day)
    tags = tags_by_day(store).get(day, [])
    last_sync = max(
        (
            str(state["last_synced_at"])
            for state in store.sync_states()
            if state.get("last_synced_at")
        ),
        default=None,
    )

    experiment_documents = store.documents_for("experiment")
    logs = store.documents_for("experiment_log")
    log_counts: dict[str, int] = {}
    for log in logs:
        experiment_id = str(log.get("experiment") or "")
        log_counts[experiment_id] = log_counts.get(experiment_id, 0) + 1
    experiments = [
        {
            "id": document.get("id"),
            "name": document.get("name"),
            "metric": EXPERIMENT_METRICS.get(
                str(document.get("metric")), ("", str(document.get("metric")), 1)
            )[1],
            "start": document.get("start"),
            "end": document.get("end"),
            "days": document.get("days"),
            "status": document.get("status"),
            "logged": log_counts.get(str(document.get("id")), 0),
        }
        for document in reversed(experiment_documents)
        if document.get("status") == "active"
    ][:5]

    circadian = build_circadian(
        store,
        rows=rows,
        bedtime=forecast.bedtime,
        wake=forecast.wake,
    )
    hypnogram = build_hypnogram(store, day=day)
    sleep_row = current
    sleep_fallback = False
    if (
        hypnogram is not None
        and hypnogram.day != day
        and current.get("sleep_duration") is None
    ):
        earlier = next(
            (row for row in rows if str(row.get("day")) == hypnogram.day),
            None,
        )
        if earlier is not None and earlier.get("sleep_duration") is not None:
            sleep_row = earlier
            sleep_fallback = True
    duration = sleep_row.get("sleep_duration")
    deep = sleep_row.get("deep_sleep")
    rem = sleep_row.get("rem_sleep")
    light = (
        float(duration) - float(deep or 0) - float(rem or 0)
        if isinstance(duration, (int, float))
        else None
    )
    current_duration = current.get("sleep_duration")
    current_deep = current.get("deep_sleep")
    current_rem = current.get("rem_sleep")
    current_light = (
        float(current_duration) - float(current_deep or 0) - float(current_rem or 0)
        if isinstance(current_duration, (int, float))
        else None
    )
    pulse = build_pulse(store)
    highlights = build_highlights(
        store,
        rows=rows,
        radar_result=radar_result,
        forecast=forecast,
    )
    breakdown = build_breakdown(store, day)
    if breakdown is not None:
        breakdown["trend"] = build_breakdown_trend(store, days=30)
    baseline_rows = [
        row
        for row in rows
        if isinstance(row.get("sleep_duration"), (int, float))
        and row.get("day")
        and sleep_row.get("day")
        and str(row["day"]) < str(sleep_row["day"])
    ][-14:]
    sleep_baseline = None
    if len(baseline_rows) >= 3:
        median_duration = float(median(row["sleep_duration"] for row in baseline_rows))
        sleep_baseline = {
            "days": len(baseline_rows),
            "hours": round(median_duration / 3600, 2),
            "delta_hours": round((float(duration) - median_duration) / 3600, 2)
            if isinstance(duration, (int, float))
            else None,
        }

    return {
        "generated_at": iso_now(),
        "last_sync": last_sync,
        "day": day,
        "empty": False,
        "scores": {
            "readiness": current.get("readiness_score"),
            "sleep": current.get("sleep_score"),
            "activity": current.get("activity_score"),
        },
        "sleep": {
            "day": day,
            "hours": round(float(current_duration) / 3600, 2)
            if isinstance(current_duration, (int, float))
            else None,
            "deep_hours": round(float(current_deep) / 3600, 2)
            if isinstance(current_deep, (int, float))
            else None,
            "rem_hours": round(float(current_rem) / 3600, 2)
            if isinstance(current_rem, (int, float))
            else None,
            "light_hours": round(float(current_light) / 3600, 2)
            if isinstance(current_light, (int, float)) and current_light > 0
            else None,
            "efficiency": current.get("efficiency"),
            "latency_min": round(float(current["latency"]) / 60)
            if isinstance(current.get("latency"), (int, float))
            else None,
            "bedtime": _clock(current.get("bedtime_start")),
            "wake": _clock(current.get("bedtime_end")),
            "awakenings": hypnogram.awakenings
            if hypnogram is not None and hypnogram.day == day
            else None,
            "longest_deep_min": hypnogram.longest_deep_min
            if hypnogram is not None and hypnogram.day == day
            else None,
            "structure": {
                "day": sleep_row.get("day"),
                "fallback": sleep_fallback,
                "hours": round(float(duration) / 3600, 2)
                if isinstance(duration, (int, float))
                else None,
                "deep_hours": round(float(deep) / 3600, 2)
                if isinstance(deep, (int, float))
                else None,
                "rem_hours": round(float(rem) / 3600, 2)
                if isinstance(rem, (int, float))
                else None,
                "light_hours": round(float(light) / 3600, 2)
                if isinstance(light, (int, float)) and light > 0
                else None,
                "efficiency": sleep_row.get("efficiency"),
                "latency_min": round(float(sleep_row["latency"]) / 60)
                if isinstance(sleep_row.get("latency"), (int, float))
                else None,
                "bedtime": _clock(sleep_row.get("bedtime_start")),
                "wake": _clock(sleep_row.get("bedtime_end")),
                "awakenings": hypnogram.awakenings if hypnogram is not None else None,
                "longest_deep_min": hypnogram.longest_deep_min
                if hypnogram is not None
                else None,
                "baseline": sleep_baseline,
            },
        },
        "vitals": {
            "hrv": current.get("hrv"),
            "rhr": round(float(current["heart_rate"]))
            if isinstance(current.get("heart_rate"), (int, float))
            else None,
            "lowest_hr": current.get("lowest_heart_rate"),
            "temp": _round(current.get("temperature_deviation"), 2),
            "spo2": _round(current.get("spo2"), 1),
            "breath": _round(current.get("breath"), 1),
        },
        "activity": {
            "steps": current.get("steps"),
            "calories": current.get("active_calories"),
        },
        "battery": {
            "level": battery_info.level
            if battery_info.level is not None
            else battery.get("level"),
            "charging": battery_info.charging,
            "days_left": battery_info.days_left,
            "hours_left": battery_info.hours_left,
            "rate_per_day": battery_info.rate_per_day,
            "status": battery_info.status,
        },
        "radar": {
            "status": radar_result.status,
            "score": radar_result.score,
            "baseline_days": radar_result.baseline_days,
            "summary": radar_result.summary,
            "signals": [
                {
                    "key": signal.key,
                    "label": signal.label,
                    "value": signal.value,
                    "baseline": signal.baseline,
                    "z": signal.z,
                    "severity": signal.severity,
                    "detail": signal.detail,
                }
                for signal in radar_result.signals
            ],
        },
        "forecast": {
            "bedtime": forecast.bedtime,
            "wake": forecast.wake,
            "duration_hours": forecast.duration_hours,
            "sleep_score": forecast.sleep_score,
            "readiness_score": forecast.readiness_score,
            "sleep_debt_hours": forecast.sleep_debt_hours,
            "confidence": forecast.confidence,
            "accuracy": forecast_accuracy(store),
        },
        "coach": {
            "status": coach.status,
            "training": coach.training,
            "workout": coach.workout,
            "focus": coach.focus,
            "reasons": coach.reasons[:3],
        },
        "health": {
            "steps": health_document.get("steps"),
            "distance_km": health_document.get("distance_km"),
            "exercise_min": health_document.get("exercise_min"),
            "sleep_hours": health_document.get("sleep_hours"),
            "hr_avg": health_document.get("hr_avg"),
            "resting_hr": health_document.get("resting_hr"),
            "hrv_sdnn": health_document.get("hrv_sdnn"),
            "spo2": health_document.get("spo2"),
        },
        "tags": tags,
        "experiments": experiments,
        "highlights": [highlight.as_dict() for highlight in highlights],
        "breakdown": breakdown,
        "circadian": {
            "bedtime": forecast.bedtime,
            "wake": forecast.wake,
            "caffeine_cutoff": circadian.caffeine_cutoff,
            "light_window": circadian.light_window,
            "midpoint": circadian.midpoint,
            "regularity_min": circadian.regularity_min,
            "social_jetlag_min": circadian.social_jetlag_min,
        },
        "hypnogram": hypnogram.as_dict() if hypnogram else None,
        "pulse": pulse.as_dict(),
        "weather": _weather() if include_weather else None,
        "week": [_chart_row(row) for row in rows[-7:]],
        "month": [_chart_row(row) for row in rows[-30:]],
    }


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def _png(size: int) -> bytes:
    center = (size - 1) / 2
    raw = bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            dx = (x - center) / size
            dy = (y - center) / size
            distance = math.sqrt(dx * dx + dy * dy)
            if 0.30 <= distance <= 0.42:
                angle = (math.atan2(dy, dx) + math.pi) / (2 * math.pi)
                red = int(45 + 125 * angle)
                green = int(230 - 55 * angle)
                blue = int(190 + 45 * angle)
            else:
                red, green, blue = 9, 13, 19
            raw += bytes((red, green, blue, 255))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _chunk(b"IEND", b"")
    )


_icon_cache: dict[int, bytes] = {}


def icon(size: int) -> bytes:
    if size not in _icon_cache:
        _icon_cache[size] = _png(size)
    return _icon_cache[size]


_sync_lock = threading.Lock()

MANIFEST = {
    "name": "Oura Copilot",
    "short_name": "Oura",
    "description": "Локальный кокпит Oura: сон, readiness, радар и прогноз.",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#070a0f",
    "theme_color": "#070a0f",
    "lang": "ru",
    "icons": [
        {"src": "/icon-180.png", "sizes": "180x180", "type": "image/png"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
    ],
}


SERVICE_WORKER = """
const CACHE = 'oura-copilot-v1';
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll([
    '/manifest.webmanifest', '/icon-180.png', '/icon-512.png'
  ])).catch(() => null));
  self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith('/api/')) return;
  event.respondWith(
    fetch(event.request).then((response) => {
      const copy = response.clone();
      caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => null);
      return response;
    }).catch(() => caches.match(event.request))
  );
});
"""


_STATIC_DIR = Path(__file__).with_name("static")


def dashboard_html() -> str:
    name = "index.ru.html" if get_language() == "ru" else "index.html"
    return (_STATIC_DIR / name).read_text(encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = f"OuraCopilot/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    @property
    def token(self) -> str | None:
        return getattr(self.server, "token", None)

    def _cookie_token(self) -> str | None:
        header = self.headers.get("Cookie")
        if not header:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(header)
        except Exception:
            return None
        morsel = cookie.get("oura_token")
        return morsel.value if morsel else None

    def _authorized(self, query: dict[str, list[str]]) -> bool:
        token = self.token
        if not token:
            return True
        supplied = self.headers.get("X-Oura-Token")
        if not supplied:
            authorization = self.headers.get("Authorization", "")
            if authorization.lower().startswith("bearer "):
                supplied = authorization[7:].strip()
        if not supplied:
            supplied = (query.get("token") or [None])[0]
        if not supplied:
            supplied = self._cookie_token()
        return bool(supplied) and hmac.compare_digest(str(supplied), token)

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        if body and (
            content_type.startswith("text/html")
            or content_type.startswith("text/plain")
        ):
            body = localize(body.decode("utf-8")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        user_content = frozenset({"tags", "experiments", "notes", "note"})
        self._send(
            status,
            json.dumps(
                localize_data(payload, skip_keys=user_content), ensure_ascii=False
            ).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _unauthorized(self, wants_json: bool) -> None:
        if wants_json:
            self._json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "unauthorized", "hint": "Открой /?token=… из вывода serve"},
            )
            return
        body = (
            "<!doctype html><meta charset=utf-8>"
            "<body style='background:#080b10;color:#e8eef6;font-family:-apple-system;"
            "padding:40px;line-height:1.6'><h2>Нет доступа</h2>"
            "<p>Открой ссылку с токеном, которую напечатал <code>oura-copilot serve</code>.</p>"
            "<p style='color:#8a98ab'>Токен лежит в ~/.config/oura-copilot/http_token</p>"
        ).encode("utf-8")
        self._send(HTTPStatus.UNAUTHORIZED, body, "text/html; charset=utf-8")

    def _apply_language(self, query: dict[str, list[str]]) -> str | None:
        requested = (query.get("lang") or [None])[0]
        if requested in SUPPORTED:
            set_thread_language(requested)
            return requested
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get("oura_lang")
        if morsel and morsel.value in SUPPORTED:
            set_thread_language(morsel.value)
            return morsel.value
        set_thread_language(None)
        return None

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        requested_lang = (query.get("lang") or [None])[0]
        language = self._apply_language(query)
        if requested_lang in SUPPORTED and language:
            token = (query.get("token") or [None])[0]
            location = f"/?token={token}" if token else "/"
            cookie = (
                f"oura_lang={language}; Path=/; SameSite=Lax; Max-Age=31536000"
            )
            self._send(
                HTTPStatus.FOUND,
                b"",
                "text/plain; charset=utf-8",
                {"Location": location, "Set-Cookie": cookie},
            )
            return

        if path == "/healthz":
            self._json(HTTPStatus.OK, {"ok": True})
            return
        if path in {"/manifest.webmanifest", "/sw.js", "/icon-180.png", "/icon-512.png"}:
            self._static(path)
            return

        wants_json = path.startswith("/api/")
        if not self._authorized(query):
            self._unauthorized(wants_json)
            return

        if path == "/" and (query.get("token") or [None])[0]:
            cookie = (
                f"oura_token={(query.get('token') or [''])[0]}; Path=/; "
                "HttpOnly; SameSite=Lax; Max-Age=31536000"
            )
            self._send(
                HTTPStatus.FOUND,
                b"",
                "text/plain; charset=utf-8",
                {"Location": "/", "Set-Cookie": cookie},
            )
            return

        if path == "/":
            self._send(
                HTTPStatus.OK,
                dashboard_html().encode("utf-8"),
                "text/html; charset=utf-8",
            )
            return
        if path == "/api/summary":
            with Store() as store:
                self._json(HTTPStatus.OK, summary_payload(store))
            return
        if path == "/api/brief":
            include_weather = (query.get("weather") or ["1"])[0] not in {"0", "false", "no"}
            include_calendar = (query.get("calendar") or ["1"])[0] not in {"0", "false", "no"}
            day = (query.get("day") or [None])[0]
            short = (query.get("short") or ["0"])[0] in {"1", "true", "yes"}
            with Store() as store:
                text = briefing_text(
                    store,
                    day=day,
                    include_weather=include_weather,
                    include_calendar=include_calendar,
                )
            if short:
                text = strip_markdown(text)
                text = text[:700].rsplit("\n", 1)[0] + "…"
            self._send(HTTPStatus.OK, text.encode("utf-8"), "text/plain; charset=utf-8")
            return
        if path == "/api/ask":
            question = (query.get("q") or [""])[0].strip()[:500]
            if not question:
                self._json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Параметр q обязателен"},
                )
                return
            fast = (query.get("fast") or ["0"])[0] in {"1", "true", "yes"}
            runner = (lambda _prompt: None) if fast else (
                lambda prompt: run_llm(prompt, timeout=25, title="Oura ask")
            )
            with Store() as store:
                answer, _used_llm = answer_question(
                    store,
                    question,
                    llm_runner=runner,
                )
            if fast:
                answer = answer.replace(
                    "Локальная модель сейчас недоступна, поэтому вот сухая выжимка:",
                    "Быстрая выжимка по данным:",
                    1,
                )
            self._send(
                HTTPStatus.OK,
                answer.encode("utf-8"),
                "text/plain; charset=utf-8",
            )
            return
        if path == "/api/status":
            with Store() as store:
                self._json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "day": local_today().isoformat(),
                        "generated_at": iso_now(),
                        "documents": store.counts(),
                    },
                )
            return
        self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        self._apply_language(query)
        wants_json = path.startswith("/api/")
        if not self._authorized(query):
            self._unauthorized(wants_json)
            return
        if path not in {"/api/health/ingest", "/api/tag", "/api/sync"}:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 65_536:
                raise ValueError("Нужно тело JSON до 64 КБ")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Нужен JSON-объект")
            if path == "/api/sync":
                if not _sync_lock.acquire(blocking=False):
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": "Синхронизация уже идёт"},
                    )
                    return
                try:
                    days = max(1, min(30, int(payload.get("days") or 7)))
                    include_hr = bool(payload.get("include_heart_rate", True))
                    client = build_client()
                    with Store() as store:
                        results = sync_all(
                            store,
                            client,
                            days=days,
                            include_heart_rate=include_hr,
                            hr_days=min(days, 7),
                        )
                        latest_day = store.latest_day()
                finally:
                    _sync_lock.release()
                self._json(
                    HTTPStatus.OK,
                    {
                        "ok": any(result.ok for result in results),
                        "latest_day": latest_day,
                        "results": [
                            {
                                "endpoint": result.endpoint,
                                "ok": result.ok,
                                "documents": result.documents,
                                "error": result.error,
                            }
                            for result in results
                        ],
                    },
                )
                return
            if path == "/api/health/ingest":
                with Store() as store:
                    document = ingest_health_day(store, payload)
                self._json(
                    HTTPStatus.OK,
                    {"ok": True, "day": document.get("day"), "document": document},
                )
                return
            tag = str(payload.get("tag") or "").strip()
            if not tag:
                raise ValueError("Нужен параметр tag")
            with Store() as store:
                document = add_tag(
                    store,
                    tag,
                    day=payload.get("day"),
                    note=str(payload.get("note") or ""),
                )
            self._json(HTTPStatus.OK, {"ok": True, "tag": document})
        except OuraAuthError as exc:
            self._json(HTTPStatus.UNAUTHORIZED, {"error": str(exc)})
        except OuraAPIError as exc:
            self._json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def _static(self, path: str) -> None:
        if path == "/manifest.webmanifest":
            body = json.dumps(MANIFEST, ensure_ascii=False).encode("utf-8")
            self._send(HTTPStatus.OK, body, "application/manifest+json; charset=utf-8")
        elif path == "/sw.js":
            self._send(HTTPStatus.OK, SERVICE_WORKER.encode("utf-8"), "text/javascript; charset=utf-8")
        elif path == "/icon-180.png":
            self._send(HTTPStatus.OK, icon(180), "image/png")
        elif path == "/icon-512.png":
            self._send(HTTPStatus.OK, icon(512), "image/png")


def _lan_address() -> str | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return str(sock.getsockname()[0])
    except OSError:
        return None
    finally:
        sock.close()


def serve(
    host: str = "127.0.0.1",
    port: int = 8787,
    token: str | None = None,
    use_auth: bool = True,
) -> int:
    token = token if token is not None else (load_or_create_token() if use_auth else None)
    server = ThreadingHTTPServer((host, port), Handler)
    server.token = token  # type: ignore[attr-defined]
    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    interactive = sys.stdout.isatty()
    print(f"Oura Copilot: http://{display_host}:{port}/")
    if host in {"0.0.0.0", "::"}:
        lan = _lan_address()
        if lan:
            print(f"Для iPad/iPhone: http://{lan}:{port}/")
    if token:
        if interactive:
            print(f"Токен: {token}")
            print(f"Ссылка: http://{display_host}:{port}/?token={token}")
            if host in {"0.0.0.0", "::"}:
                lan = _lan_address()
                if lan:
                    print(f"Ссылка для iPad: http://{lan}:{port}/?token={token}")
        else:
            print(f"Токен: {http_token_path()} (права 600)")
    else:
        print("Авторизация выключена — сервер доступен всем в сети.")
    print("Ctrl+C — остановить.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        server.server_close()
    return 0
