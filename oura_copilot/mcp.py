from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .api import OuraAuthError, OuraClient
from .breakdown import breakdown_markdown
from .coach import build_plan, coach_markdown
from .db import Store
from .detective import detective_markdown
from .experiments import experiment_markdown, experiments_markdown
from .health import health_markdown
from .hypnogram import hypnogram_markdown
from .i18n import localize_data
from .insights import forecast_markdown, radar_markdown
from .pulse import pulse_markdown
from .report import (
    METRICS,
    report_markdown,
    sql_table,
    status,
    today_summary,
    trend,
    week_summary,
)
from .store import load_credentials, update_credentials
from .syncer import format_sync_results, sync_all


TOOLS: list[dict[str, Any]] = [
    {
        "name": "today",
        "description": (
            "Сводка Oura за последний доступный день: сон и фазы, readiness, "
            "температура, HRV, активность, стресс, SpO2, окно сна и батарея."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "day": {
                    "type": "string",
                    "description": "Дата YYYY-MM-DD. По умолчанию последний доступный день.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "week",
        "description": "Таблица и средние показатели Oura за последние N дней.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 90,
                    "default": 7,
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "trend",
        "description": (
            "Тренд одной метрики по дням со sparkline и статистикой. "
            f"Доступные метрики: {', '.join(METRICS)}."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "enum": list(METRICS)},
                "days": {
                    "type": "integer",
                    "minimum": 7,
                    "maximum": 365,
                    "default": 30,
                },
            },
            "required": ["metric"],
            "additionalProperties": False,
        },
    },
    {
        "name": "report",
        "description": (
            "Markdown-отчёт за N дней: средние, сон, readiness, активность, "
            "восстановление, корреляции, теги и наблюдения."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": 7,
                    "maximum": 365,
                    "default": 30,
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "radar",
        "description": (
            "Радар отклонений от личной базовой линии: HRV, пульс сна, температура, "
            "SpO2, дыхание, readiness, сон и стресс. Не диагноз."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": 7,
                    "maximum": 90,
                    "default": 21,
                },
                "day": {"type": "string", "description": "Дата YYYY-MM-DD"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "forecast",
        "description": (
            "Цифровой двойник: прогноз сна и readiness для сценария отбоя/подъёма "
            "и сравнение нескольких вариантов."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "bedtime": {"type": "string", "description": "Отбой HH:MM"},
                "wake": {"type": "string", "description": "Подъём HH:MM"},
                "need_hours": {"type": "number", "default": 8.0},
                "days": {
                    "type": "integer",
                    "minimum": 7,
                    "maximum": 365,
                    "default": 30,
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "sleep",
        "description": (
            "Гипнограмма ночи: фазы по 30-секундным данным, пробуждения, "
            "самый длинный глубокий блок и минуты по фазам."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "day": {"type": "string", "description": "Дата YYYY-MM-DD"}
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "breakdown",
        "description": (
            "Из чего Oura сложила readiness и сон: вклады факторов, слабое "
            "звено дня и наглядные бары. Без пересчёта весов Oura."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "day": {"type": "string", "description": "Дата YYYY-MM-DD"}
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "pulse",
        "description": (
            "Сырой пульс кольца: sparkline, средний, минимум, максимум и "
            "ночной покой (10-й перцентиль)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "hours": {
                    "type": "integer",
                    "minimum": 2,
                    "maximum": 168,
                    "default": 36,
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "coach",
        "description": (
            "План дня: статус восстановления, тренировка, окно сна и причины. "
            "Учитывает readiness, сон-долг, HRV и нагрузку."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "day": {"type": "string", "description": "Дата YYYY-MM-DD"}
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "health",
        "description": (
            "Сводка Apple Health: шаги, дистанция, упражнения, сон, пульс, "
            "HRV и тренировки. Работает после health-import."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 365,
                    "default": 7,
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "detective",
        "description": (
            "Лаговые корреляции: что влияет на readiness, сон, HRV и пульс. "
            "Учитывает погоду, календарь и локальные теги. Нужно 14+ дней данных."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": 14,
                    "maximum": 365,
                    "default": 60,
                },
                "day": {
                    "type": "string",
                    "description": "Разобрать конкретный день YYYY-MM-DD",
                },
                "weather": {"type": "boolean", "default": True},
                "calendar": {"type": "boolean", "default": True},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "experiments",
        "description": "Список n-of-1 экспериментов и статус отметок по дням.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "experiment_report",
        "description": (
            "Отчёт по эксперименту: adherence, средние в дни вмешательства и "
            "контроля, effect size и permutation test."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "query",
        "description": (
            "Read-only SQL по локальной SQLite. Таблицы: documents(endpoint, id, day, "
            "data JSON, fetched_at), sync_state, meta. Views: v_daily, v_sleep, "
            "v_daily_sleep, v_daily_readiness, v_daily_activity. Только SELECT/WITH/EXPLAIN."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "default": 50,
                },
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "status",
        "description": "Статус OAuth-токена, локальной базы и последней синхронизации.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "sync",
        "description": (
            "Забрать свежие данные из Oura API в локальную базу. "
            "По умолчанию 7 дней; include_heart_rate добавляет сырой пульс."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 90,
                    "default": 7,
                },
                "include_heart_rate": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
]


def _client_from_credentials() -> OuraClient:
    credentials = load_credentials()
    if not credentials.get("access_token"):
        raise OuraAuthError(
            "Нет токена Oura. Запусти `oura-copilot auth` в терминале, "
            "затем повтори запрос."
        )
    return OuraClient(
        access_token=credentials.get("access_token"),
        refresh_token=credentials.get("refresh_token"),
        expires_at=credentials.get("expires_at"),
        client_id=credentials.get("client_id"),
        client_secret=credentials.get("client_secret"),
        on_tokens=lambda tokens: update_credentials(**tokens),
    )


def _tool_result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        if name == "today":
            day = arguments.get("day")
            with Store() as store:
                return _tool_result(today_summary(store, day=day))
        if name == "week":
            days = int(arguments.get("days", 7))
            with Store() as store:
                return _tool_result(week_summary(store, days=days))
        if name == "trend":
            metric = arguments.get("metric")
            if not metric:
                return _tool_result("Нужен параметр metric", is_error=True)
            days = int(arguments.get("days", 30))
            with Store() as store:
                return _tool_result(trend(store, str(metric), days=days))
        if name == "report":
            days = int(arguments.get("days", 30))
            with Store() as store:
                return _tool_result(report_markdown(store, days=days))
        if name == "radar":
            days = int(arguments.get("days", 21))
            day = arguments.get("day")
            with Store() as store:
                return _tool_result(radar_markdown(store, days=days, day=day))
        if name == "forecast":
            bedtime = arguments.get("bedtime")
            wake = arguments.get("wake")
            need_hours = float(arguments.get("need_hours", 8.0))
            days = int(arguments.get("days", 30))
            with Store() as store:
                return _tool_result(
                    forecast_markdown(
                        store,
                        bedtime=bedtime,
                        wake=wake,
                        need_hours=need_hours,
                        days=days,
                    )
                )
        if name == "sleep":
            day = arguments.get("day")
            with Store() as store:
                return _tool_result(hypnogram_markdown(store, day=day))
        if name == "breakdown":
            day = arguments.get("day")
            with Store() as store:
                return _tool_result(breakdown_markdown(store, day=day))
        if name == "pulse":
            hours = int(arguments.get("hours", 36))
            with Store() as store:
                return _tool_result(pulse_markdown(store, hours=hours))
        if name == "coach":
            day = arguments.get("day")
            with Store() as store:
                return _tool_result(coach_markdown(build_plan(store, day=day)))
        if name == "health":
            days = int(arguments.get("days", 7))
            with Store() as store:
                return _tool_result(health_markdown(store, days=days))
        if name == "detective":
            days = int(arguments.get("days", 60))
            day = arguments.get("day")
            weather = bool(arguments.get("weather", True))
            calendar = bool(arguments.get("calendar", True))
            with Store() as store:
                return _tool_result(
                    detective_markdown(
                        store,
                        days=days,
                        day=day,
                        include_weather=weather,
                        include_calendar=calendar,
                    )
                )
        if name == "experiments":
            with Store() as store:
                return _tool_result(experiments_markdown(store))
        if name == "experiment_report":
            experiment = arguments.get("name")
            if not experiment:
                return _tool_result("Нужен параметр name", is_error=True)
            with Store() as store:
                return _tool_result(experiment_markdown(store, str(experiment)))
        if name == "query":
            sql = arguments.get("sql")
            if not sql:
                return _tool_result("Нужен параметр sql", is_error=True)
            limit = int(arguments.get("limit", 50))
            with Store() as store:
                return _tool_result(sql_table(store, str(sql), limit=limit))
        if name == "status":
            with Store() as store:
                return _tool_result(status(store))
        if name == "sync":
            days = int(arguments.get("days", 7))
            include_heart_rate = bool(arguments.get("include_heart_rate", False))
            client = _client_from_credentials()
            with Store() as store:
                results = sync_all(
                    store,
                    client,
                    days=days,
                    include_heart_rate=include_heart_rate,
                    hr_days=min(days, 7),
                )
                return _tool_result(format_sync_results(results))
        return _tool_result(f"Неизвестный инструмент: {name}", is_error=True)
    except Exception as exc:  # noqa: BLE001 - MCP should return errors as text
        return _tool_result(f"Ошибка: {exc}", is_error=True)


def _protocol_version(requested: Any) -> str:
    supported = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
    if isinstance(requested, str) and requested in supported:
        return requested
    return "2024-11-05"


def handle_request(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method")
    request_id = request.get("id")
    params = request.get("params") or {}

    if method is None:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32600, "message": "Invalid Request"},
        }

    if method.startswith("notifications/") or method.startswith("$/") or request_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": _protocol_version(params.get("protocolVersion")),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "oura-copilot", "version": __version__},
                "instructions": (
                    "Локальные данные Oura Ring. Начни с today или week; "
                    "для фаз сна — sleep, для разбора оценки — breakdown, "
                    "для сырого пульса — pulse, "
                    "для отклонений используй radar, для прогноза — forecast, для плана дня — coach, "
                    "для Apple Health — health, для связей — detective, "
                    "для экспериментов — experiments, для глубокого анализа — report. "
                    "Если данных нет или они "
                    "устарели, вызови sync. SQL-запросы — только read-only."
                ),
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"prompts": []}}
    if method == "logging/setLevel":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not name:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": "Missing tool name"},
            }
        if not isinstance(arguments, dict):
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": "arguments must be an object"},
            }
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": call_tool(str(name), arguments),
        }

    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _send(message: dict[str, Any]) -> None:
    sys.stdout.write(
        json.dumps(localize_data(message), ensure_ascii=False, separators=(",", ":"))
        + "\n"
    )
    sys.stdout.flush()


def run_stdio() -> int:
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "Parse error"},
                    }
                )
                continue
            if not isinstance(request, dict):
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32600, "message": "Invalid Request"},
                    }
                )
                continue
            response = handle_request(request)
            if response is not None:
                _send(response)
    except BrokenPipeError:
        return 0
    return 0
