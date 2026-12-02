from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as dt_time, timedelta
from typing import Callable, Iterable

from .api import OuraAPIError, OuraAuthError, OuraClient
from .db import Store
from .store import load_credentials, update_credentials
from .util import local_now, local_today, parse_date


@dataclass(frozen=True)
class Endpoint:
    name: str
    mode: str  # date | datetime | none
    default_days: int = 90
    always: bool = False
    optional: bool = False


ENDPOINTS: list[Endpoint] = [
    Endpoint("personal_info", "none", always=True),
    Endpoint("daily_sleep", "date"),
    Endpoint("daily_readiness", "date"),
    Endpoint("daily_activity", "date"),
    Endpoint("daily_stress", "date", optional=True),
    Endpoint("daily_resilience", "date", optional=True),
    Endpoint("daily_spo2", "date", optional=True),
    Endpoint("daily_cardiovascular_age", "date", optional=True),
    Endpoint("vo2_max", "date", optional=True),
    Endpoint("sleep", "date"),
    Endpoint("sleep_time", "date", optional=True),
    Endpoint("workout", "date", optional=True),
    Endpoint("session", "date", optional=True),
    Endpoint("tag", "date", optional=True),
    Endpoint("enhanced_tag", "date", optional=True),
    Endpoint("rest_mode_period", "date", optional=True),
    Endpoint("ring_configuration", "none", always=True, optional=True),
    Endpoint("ring_battery_level", "datetime", default_days=7, optional=True),
    Endpoint("heartrate", "datetime", default_days=7, optional=True),
]

ENDPOINT_NAMES = {endpoint.name for endpoint in ENDPOINTS}


@dataclass
class SyncResult:
    endpoint: str
    documents: int
    error: str | None = None
    start: str | None = None
    end: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def build_client() -> OuraClient:
    credentials = load_credentials()
    if not credentials.get("access_token"):
        raise OuraAuthError(
            "Нет токена Oura. Запусти `oura-copilot auth`, чтобы подключить аккаунт."
        )
    return OuraClient(
        access_token=credentials.get("access_token"),
        refresh_token=credentials.get("refresh_token"),
        expires_at=credentials.get("expires_at"),
        client_id=credentials.get("client_id"),
        client_secret=credentials.get("client_secret"),
        on_tokens=lambda tokens: update_credentials(**tokens),
    )


def _selected_endpoints(
    include_heart_rate: bool, names: Iterable[str] | None = None
) -> list[Endpoint]:
    selected: list[Endpoint] = []
    requested = {name.strip() for name in names or [] if name.strip()}
    unknown = requested - ENDPOINT_NAMES
    if unknown:
        raise ValueError(f"Неизвестные endpoint'ы: {', '.join(sorted(unknown))}")
    for endpoint in ENDPOINTS:
        if endpoint.name == "heartrate" and not include_heart_rate:
            continue
        if requested and endpoint.name not in requested:
            continue
        selected.append(endpoint)
    return selected


def sync_all(
    store: Store,
    client: OuraClient,
    days: int = 90,
    full: bool = False,
    include_heart_rate: bool = False,
    hr_days: int = 7,
    endpoints: Iterable[str] | None = None,
    overlap_days: int = 3,
    progress: Callable[[SyncResult], None] | None = None,
) -> list[SyncResult]:
    if days < 1:
        raise ValueError("days должен быть >= 1")
    today = local_today()
    results: list[SyncResult] = []

    for endpoint in _selected_endpoints(include_heart_rate, endpoints):
        if endpoint.mode == "none":
            start_date = None
            start_label = None
        else:
            span = hr_days if endpoint.name == "heartrate" else (
                endpoint.default_days if endpoint.name == "ring_battery_level" else days
            )
            start_date = today - timedelta(days=max(1, span) - 1)
            state = store.get_sync_state(endpoint.name)
            if not full and state and state.get("last_end"):
                try:
                    previous_end = parse_date(state["last_end"])
                    start_date = max(
                        start_date, previous_end - timedelta(days=max(0, overlap_days))
                    )
                except ValueError:
                    pass
            start_label = start_date.isoformat()

        try:
            if endpoint.name == "personal_info":
                document = client.get_single(endpoint.name)
                count = store.upsert_documents(endpoint.name, [document])
            elif endpoint.mode == "date":
                documents = client.get_collection(
                    endpoint.name,
                    {
                        "start_date": start_date.isoformat(),
                        "end_date": today.isoformat(),
                    },
                )
                count = store.upsert_documents(endpoint.name, documents)
            elif endpoint.mode == "datetime":
                start_dt = datetime.combine(start_date, dt_time.min).astimezone()
                end_dt = local_now()
                documents = client.get_collection(
                    endpoint.name,
                    {
                        "start_datetime": start_dt.isoformat(),
                        "end_datetime": end_dt.isoformat(),
                    },
                )
                count = store.upsert_documents(endpoint.name, documents)
            else:
                documents = client.get_collection(endpoint.name)
                count = store.upsert_documents(endpoint.name, documents)

            store.set_sync_state(endpoint.name, today.isoformat(), count)
            result = SyncResult(
                endpoint.name,
                count,
                start=start_label,
                end=today.isoformat(),
            )
        except OuraAuthError:
            raise
        except OuraAPIError as exc:
            result = SyncResult(
                endpoint.name,
                0,
                error=str(exc),
                start=start_label,
                end=today.isoformat(),
            )
        results.append(result)
        if progress:
            progress(result)

    return results


def format_sync_results(results: list[SyncResult]) -> str:
    lines: list[str] = []
    total = sum(result.documents for result in results)
    failed = [result for result in results if not result.ok]
    lines.append(f"Синхронизировано документов: {total}")
    lines.append("")
    for result in results:
        if result.ok:
            lines.append(f"  ✓ {result.endpoint:<26} {result.documents:>5}")
        else:
            lines.append(f"  ✗ {result.endpoint:<26} {result.error}")
    if failed:
        lines.append("")
        lines.append(
            f"Предупреждений: {len(failed)}. "
            "Часть из них — необязательные scopes или отсутствующие данные."
        )
    return "\n".join(lines)
