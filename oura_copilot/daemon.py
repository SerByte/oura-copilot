from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .battery import battery_forecast
from .coach import build_plan
from .config import daemon_state_path
from .db import Store
from .i18n import localize
from .insights import heart_rate_baseline, latest_heart_rate, radar, sleep_debt
from .report import build_daily_rows
from .store import auth_summary
from .telegram import (
    TelegramAPI,
    TelegramError,
    resolve_chat_id,
    resolve_token,
    telegram_text,
)
from .util import (
    format_duration,
    iso_now,
    local_now,
    parse_iso_datetime,
)


@dataclass(frozen=True)
class Alert:
    key: str
    title: str
    message: str
    severity: str = "info"
    cooldown_seconds: int = 24 * 3600


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.astimezone()


def _latest_row(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    for row in reversed(rows):
        if any(
            row.get(key) is not None
            for key in ("sleep_score", "readiness_score", "activity_score", "sleep_duration")
        ):
            return row
    return None


def _battery_alert(store: Store, now: datetime) -> Alert | None:
    document = store.latest_document("ring_battery_level")
    if not document:
        return None
    timestamp = parse_iso_datetime(document.get("timestamp"))
    level = document.get("level")
    if timestamp is None or not isinstance(level, (int, float)):
        return None
    age_hours = (now - _aware(timestamp)).total_seconds() / 3600
    if age_hours < 0 or age_hours > 24:
        return None
    if document.get("charging"):
        return None
    if level <= 20:
        return Alert(
            key="battery-low",
            title="Oura: заряди кольцо",
            message=f"Батарея {level:.0f}%. Заряди кольцо, иначе пропустишь ночь.",
            severity="warning",
            cooldown_seconds=6 * 3600,
        )
    forecast = battery_forecast(store)
    if (
        forecast.status == "ok"
        and forecast.hours_left is not None
        and forecast.hours_left < 24
    ):
        return Alert(
            key="battery-low",
            title="Oura: батареи меньше чем на сутки",
            message=(
                f"Батарея {level:.0f}%, расход {forecast.rate_per_day:.1f}%/день. "
                "Заряди кольцо днём, чтобы не пропустить ночь."
            ),
            severity="warning",
            cooldown_seconds=6 * 3600,
        )
    return None


def _token_alert(now: datetime) -> Alert | None:
    summary = auth_summary()
    if not summary["present"]:
        return Alert(
            key="token-missing",
            title="Oura: нет авторизации",
            message="Токен не найден. Запусти `oura-copilot auth`.",
            severity="warning",
            cooldown_seconds=24 * 3600,
        )
    expires_at = summary.get("expires_at")
    if not isinstance(expires_at, (int, float)):
        return None
    days = (float(expires_at) - now.timestamp()) / 86400
    if days <= 0:
        return Alert(
            key="token-expired",
            title="Oura: токен истёк",
            message="Синхронизация остановится. Запусти `oura-copilot auth`.",
            severity="warning",
            cooldown_seconds=24 * 3600,
        )
    if days > 7:
        return None
    return Alert(
        key="token-expiring",
        title="Oura: токен скоро истечёт",
        message=(
            f"Осталось {days:.0f} дн. Если обновление не сработает — "
            "запусти `oura-copilot auth`."
        ),
        severity="info",
        cooldown_seconds=24 * 3600,
    )


def _readiness_alert(row: dict[str, Any]) -> Alert | None:
    score = row.get("readiness_score")
    if not isinstance(score, (int, float)) or score >= 60:
        return None
    day = str(row.get("day"))
    return Alert(
        key=f"readiness-low-{day}",
        title="Oura: низкий readiness",
        message=(
            f"Readiness {score:.0f}. Сегодня лучше восстановление, а не тяжёлая "
            "тренировка."
        ),
        severity="warning",
    )


def _heart_rate_alert(store: Store, now: datetime) -> Alert | None:
    document, age = latest_heart_rate(store, max_age_minutes=30, now=now)
    if not document or age is None or age < 0 or age > 30:
        return None
    bpm = document.get("bpm")
    if not isinstance(bpm, (int, float)):
        return None
    baseline, count = heart_rate_baseline(store, days=7, now=now)
    triggered = False
    if baseline is not None and count >= 20:
        triggered = bpm >= baseline + 20 and bpm >= 90
    else:
        triggered = bpm >= 110
    if not triggered:
        return None
    baseline_text = (
        f"обычно около {baseline:.0f}" if baseline is not None else "базы пока мало"
    )
    return Alert(
        key="heart-rate-high",
        title="Oura: пульс выше обычного",
        message=(
            f"Пульс {bpm:.0f} уд/мин ({baseline_text}). Если это не тренировка — "
            "сядь, подыши, проверь самочувствие."
        ),
        severity="warning",
        cooldown_seconds=2 * 3600,
    )


def _stress_alert(row: dict[str, Any]) -> Alert | None:
    value = row.get("stress_high")
    if not isinstance(value, (int, float)) or value < 4 * 3600:
        return None
    day = str(row.get("day"))
    return Alert(
        key=f"stress-high-{day}",
        title="Oura: много стресса",
        message=(
            f"Высокий стресс {format_duration(value)} за день. "
            "Стоит добавить паузу и восстановление."
        ),
        severity="info",
    )


def _radar_alert(store: Store) -> Alert | None:
    result = radar(store, days=21)
    if result.status != "alert":
        return None
    flagged = [
        signal.label
        for signal in result.signals
        if signal.severity in {"watch", "alert"}
    ]
    return Alert(
        key=f"radar-alert-{result.day}",
        title="Oura: радар отклонений",
        message=(
            f"{result.summary} Сигналы: {', '.join(flagged) if flagged else '—'}."
        ),
        severity="warning",
    )


def _debt_alert(store: Store) -> Alert | None:
    rows = build_daily_rows(store, 14)
    debt, days, _ = sleep_debt(rows)
    if days < 5 or debt < 5:
        return None
    return Alert(
        key="sleep-debt",
        title="Oura: накопился сон-долг",
        message=f"Дефицит сна {debt:.1f} ч за {days} дн. Попробуй лечь раньше.",
        severity="info",
        cooldown_seconds=72 * 3600,
    )


def _stale_alert(store: Store, now: datetime) -> Alert | None:
    stats = store.stats()
    last_sync = parse_iso_datetime(stats.get("last_sync"))
    if last_sync is None:
        return None
    hours = (now - _aware(last_sync)).total_seconds() / 3600
    if hours < 36:
        return None
    return Alert(
        key=f"stale-{now.date().isoformat()}",
        title="Oura: данные устарели",
        message=(
            f"Последняя синхронизация {hours:.0f} ч назад. Открой Oura, синхронизируй "
            "кольцо и запусти `oura-copilot sync`."
        ),
        severity="info",
    )


def _wind_down_alert(store: Store, now: datetime) -> Alert | None:
    plan = build_plan(store)
    if not plan.bedtime or not plan.wake:
        return None
    try:
        hour, minute = (int(part) for part in plan.bedtime.split(":", 1))
    except (TypeError, ValueError):
        return None
    bedtime = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if bedtime <= now:
        bedtime += timedelta(days=1)
    minutes = (bedtime - now).total_seconds() / 60
    if not 0 <= minutes <= 45:
        return None
    return Alert(
        key=f"wind-down-{bedtime.date().isoformat()}",
        title="Oura: скоро окно сна",
        message=(
            f"Окно {plan.bedtime} → {plan.wake}. Осталось {round(minutes)} мин: "
            "приглуши свет, убери экраны, тяжёлую еду — на потом."
        ),
        severity="info",
        cooldown_seconds=20 * 3600,
    )


def collect_alerts(store: Store, now: datetime | None = None) -> list[Alert]:
    now = _aware(now or local_now())
    rows = build_daily_rows(store, 4)
    row = _latest_row(rows)
    alerts: list[Alert] = []

    battery = _battery_alert(store, now)
    if battery:
        alerts.append(battery)
    token = _token_alert(now)
    if token:
        alerts.append(token)
    if row is not None:
        for candidate in (
            _readiness_alert(row),
            _stress_alert(row),
            _debt_alert(store),
        ):
            if candidate:
                alerts.append(candidate)
    heart_rate = _heart_rate_alert(store, now)
    if heart_rate:
        alerts.append(heart_rate)
    radar_alert = _radar_alert(store)
    if radar_alert:
        alerts.append(radar_alert)
    stale = _stale_alert(store, now)
    if stale:
        alerts.append(stale)
    wind_down = _wind_down_alert(store, now)
    if wind_down:
        alerts.append(wind_down)
    return alerts


# ----------------------------------------------------------------------
# State and delivery
# ----------------------------------------------------------------------


def load_state(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else daemon_state_path()
    if not target.exists():
        return {"sent": {}}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sent": {}}
    if not isinstance(payload, dict):
        return {"sent": {}}
    payload.setdefault("sent", {})
    return payload


def save_state(state: dict[str, Any], path: str | Path | None = None) -> None:
    target = Path(path) if path else daemon_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    temporary.replace(target)


def due_alerts(
    alerts: list[Alert], state: dict[str, Any], now: datetime
) -> list[Alert]:
    sent = state.setdefault("sent", {})
    due: list[Alert] = []
    for alert in alerts:
        last = parse_iso_datetime(sent.get(alert.key))
        if last is None:
            due.append(alert)
            continue
        age = (now - _aware(last)).total_seconds()
        if age < 0 or age >= alert.cooldown_seconds:
            due.append(alert)
    return due


def mark_sent(alerts: list[Alert], state: dict[str, Any], now: datetime) -> None:
    sent = state.setdefault("sent", {})
    stamp = now.isoformat(timespec="seconds")
    for alert in alerts:
        sent[alert.key] = stamp
    cutoff = now - timedelta(days=30)
    for key, value in list(sent.items()):
        parsed = parse_iso_datetime(value)
        if parsed is None or _aware(parsed) < cutoff:
            del sent[key]


def notify_macos(alert: Alert) -> bool:
    message = localize(alert.message).replace('"', "'").replace("\n", " ")
    title = localize(alert.title).replace('"', "'")
    script = (
        f'display notification "{message}" with title "{title}" '
        'sound name "Glass"'
    )
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def telegram_enabled() -> bool:
    return os.environ.get("OURA_DAEMON_TELEGRAM", "1").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def notify_telegram(alert: Alert) -> bool:
    if not telegram_enabled():
        return False
    token = resolve_token()
    chat_id = resolve_chat_id()
    if not token or not chat_id:
        return False
    text = telegram_text(f"**{alert.title}**\n\n{alert.message}")
    try:
        TelegramAPI(token).send_message(chat_id, text)
    except (TelegramError, OSError):
        return False
    return True


def run_hook(alert: Alert) -> None:
    hook = os.environ.get("OURA_DAEMON_HOOK")
    if not hook:
        return
    environment = os.environ.copy()
    environment.update(
        {
            "OURA_ALERT_KEY": alert.key,
            "OURA_ALERT_TITLE": localize(alert.title),
            "OURA_ALERT_MESSAGE": localize(alert.message),
            "OURA_ALERT_SEVERITY": alert.severity,
        }
    )
    try:
        subprocess.run(
            hook,
            shell=True,
            env=environment,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def tick(
    store: Store | None = None,
    notify: bool = True,
    dry_run: bool = False,
    now: datetime | None = None,
    state_path: str | Path | None = None,
) -> list[Alert]:
    now = _aware(now or local_now())
    if store is None:
        with Store() as opened:
            return tick(
                opened,
                notify=notify,
                dry_run=dry_run,
                now=now,
                state_path=state_path,
            )

    alerts = collect_alerts(store, now=now)
    state = load_state(state_path)
    due = due_alerts(alerts, state, now)
    if dry_run:
        return due

    mark_sent(due, state, now)
    state["last_tick"] = now.isoformat(timespec="seconds")
    save_state(state, state_path)
    if notify:
        for alert in due:
            notify_macos(alert)
            notify_telegram(alert)
            run_hook(alert)
    return due


def format_alerts(alerts: list[Alert]) -> str:
    if not alerts:
        return "Событий нет."
    lines = [f"**Oura Daemon** — событий: {len(alerts)}", ""]
    for alert in alerts:
        lines.append(f"- **{alert.title}** — {alert.message}")
    return "\n".join(lines)


def status_text(state_path: str | Path | None = None) -> str:
    state = load_state(state_path)
    sent = state.get("sent", {})
    lines = ["**Oura Daemon**", ""]
    lines.append(f"Последний tick: {state.get('last_tick') or '—'}")
    lines.append(f"Отправлено ключей: {len(sent)}")
    if sent:
        lines.append("")
        recent = sorted(sent.items(), key=lambda item: item[1], reverse=True)[:10]
        for key, stamp in recent:
            lines.append(f"  {key:<32} {stamp}")
    lines.append("")
    lines.append(f"State: `{state_path or daemon_state_path()}`")
    return "\n".join(lines)


def run_loop(interval: int = 300, notify: bool = True) -> int:
    interval = max(30, int(interval))
    print(f"[{iso_now()}] Oura daemon запущен, интервал {interval} с", flush=True)
    try:
        while True:
            try:
                alerts = tick(notify=notify)
                if alerts:
                    print(f"[{iso_now()}] {format_alerts(alerts)}", flush=True)
            except Exception as exc:  # noqa: BLE001 - daemon must survive bad data
                print(f"[{iso_now()}] ошибка tick: {exc}", flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        print(f"[{iso_now()}] Oura daemon остановлен", flush=True)
        return 0
