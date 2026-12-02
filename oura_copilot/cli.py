from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .api import OuraAPIError, OuraAuthError
from .ask import ask_markdown
from .auth import authenticate, revoke
from .backup import (
    create_backup,
    export_documents,
    format_backup_result,
    format_export_result,
)
from .briefing import (
    briefing_text,
    calendar_events,
    fetch_weather,
    speak_text,
)
from .breakdown import breakdown_markdown
from .coach import build_plan, coach_markdown, plan_json, save_ics
from .config import weather_location
from .daemon import (
    format_alerts,
    run_loop,
    status_text as daemon_status,
    tick,
)
from .db import Store
from .detective import detective_markdown
from .diary import diary_for_day
from .experiments import (
    METRICS as EXPERIMENT_METRICS,
    experiment_markdown,
    experiments_markdown,
    log_experiment,
    start_experiment,
    stop_experiment,
)
from .evening import evening_markdown
from .health import format_import_result, health_markdown, import_health
from .hypnogram import hypnogram_markdown
from .i18n import SUPPORTED, get_language, localize, set_language
from .insights import forecast_markdown, radar_markdown
from .pulse import pulse_markdown
from .mcp import run_stdio
from .report import (
    METRICS,
    report_markdown,
    sql_table,
    status,
    today_summary,
    trend,
    week_summary,
)
from .server import serve
from .store import delete_credentials, load_credentials, storage_label
from .syncer import ENDPOINT_NAMES, build_client, format_sync_results, sync_all
from .tags import add_tag, remove_tag, tags_markdown
from .telegram import (
    REPLY_KEYBOARD,
    TelegramAPI,
    TelegramError,
    resolve_chat_id,
    resolve_token,
    run_bot,
    save_chat_id,
    save_token,
    split_message,
    telegram_text,
    whoami,
)
from .weekly import weekly_markdown
from .wrapped import build_wrapped, wrapped_markdown


def cmd_auth(args: argparse.Namespace) -> int:
    credentials = authenticate(port=args.port, timeout=args.timeout)
    print()
    print(f"Готово. Токен сохранён: {storage_label()}")
    print(f"Scope: {credentials.get('scope') or '—'}")
    print("Дальше: `oura-copilot sync --days 90`")
    return 0


def cmd_logout(_args: argparse.Namespace) -> int:
    credentials = load_credentials()
    revoke(credentials.get("access_token"))
    delete_credentials()
    print("Доступ Oura удалён из локального хранилища.")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    client = build_client()
    with Store() as store:
        def progress(result) -> None:
            if result.ok:
                print(
                    f"  {result.endpoint:<26} {result.documents:>5}",
                    file=sys.stderr,
                    flush=True,
                )
            else:
                print(
                    f"  {result.endpoint:<26} ошибка: {result.error}",
                    file=sys.stderr,
                    flush=True,
                )

        results = sync_all(
            store,
            client,
            days=args.days,
            full=args.full,
            include_heart_rate=args.include_heart_rate,
            hr_days=args.hr_days,
            endpoints=args.endpoint,
            progress=progress,
        )
        print(format_sync_results(results))
        if not any(result.ok for result in results):
            return 1
    return 0


def cmd_today(args: argparse.Namespace) -> int:
    with Store() as store:
        print(today_summary(store, day=args.day))
    return 0


def cmd_week(args: argparse.Namespace) -> int:
    with Store() as store:
        print(week_summary(store, days=args.days))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    with Store() as store:
        markdown = report_markdown(store, days=args.days)
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown + "\n", encoding="utf-8")
        print(f"Отчёт сохранён: {path}")
    else:
        print(markdown)
    return 0


def cmd_trend(args: argparse.Namespace) -> int:
    with Store() as store:
        print(trend(store, args.metric, days=args.days))
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    with Store() as store:
        print(status(store))
    return 0


def cmd_lang(args: argparse.Namespace) -> int:
    if args.language:
        set_language(args.language)
    if get_language() == "ru":
        print(f"Язык: {get_language()}")
        print("Переключение: oura-copilot lang en|ru")
    else:
        print(f"Language: {get_language()}")
        print("Switch: oura-copilot lang en|ru")
    return 0


def cmd_sql(args: argparse.Namespace) -> int:
    with Store() as store:
        print(sql_table(store, args.query, limit=args.limit))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    destination = Path(args.dir).expanduser() if args.dir else None
    try:
        path = create_backup(destination=destination, keep=args.keep)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(format_backup_result(path))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).expanduser()
    paths = export_documents(
        out_dir,
        endpoint=args.endpoint,
        fmt=args.format,
    )
    print(format_export_result(paths, out_dir))
    return 0


def cmd_mcp(_args: argparse.Namespace) -> int:
    return run_stdio()


def cmd_radar(args: argparse.Namespace) -> int:
    with Store() as store:
        print(radar_markdown(store, days=args.days, day=args.day))
    return 0


def cmd_forecast(args: argparse.Namespace) -> int:
    with Store() as store:
        print(
            forecast_markdown(
                store,
                bedtime=args.bedtime,
                wake=args.wake,
                need_hours=args.need,
                days=args.days,
            )
        )
    return 0


def _briefing_context(args: argparse.Namespace) -> tuple[str, str | None]:
    weather = None
    city = None
    if not args.no_weather:
        latitude, longitude, city = weather_location()
        weather = fetch_weather(latitude, longitude)
        if weather is None:
            print("Погода: не удалось получить прогноз.", file=sys.stderr)
    events = None
    if not args.no_calendar:
        events, error = calendar_events()
        if error:
            print(f"Календарь: {error}", file=sys.stderr)
            events = None
    with Store() as store:
        text = briefing_text(
            store,
            day=getattr(args, "day", None),
            weather=weather,
            events=events,
            city=city,
            include_weather=not args.no_weather,
            include_calendar=not args.no_calendar,
        )
    return text, city


def cmd_brief(args: argparse.Namespace) -> int:
    text, _ = _briefing_context(args)
    print(text)
    if args.speak:
        if not speak_text(text, voice=args.voice):
            print("Не удалось озвучить брифинг.", file=sys.stderr)
    return 0


def cmd_diary(args: argparse.Namespace) -> int:
    with Store() as store:
        path, markdown = diary_for_day(
            store,
            day=args.day,
            use_llm=args.llm,
            path=args.out,
        )
    if args.stdout:
        print(markdown)
    print(f"Дневник: {path}")
    return 0


def cmd_health_import(args: argparse.Namespace) -> int:
    with Store() as store:
        result = import_health(args.path, store, replace=args.replace)
    print(format_import_result(result))
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    with Store() as store:
        print(health_markdown(store, days=args.days))
    return 0


def cmd_experiment(args: argparse.Namespace) -> int:
    with Store() as store:
        action = args.experiment_action
        if action == "start":
            document = start_experiment(
                store,
                args.name,
                metric=args.metric,
                days=args.days,
                hypothesis=args.hypothesis or "",
                start_day=args.start,
            )
            print(
                f"Эксперимент `{document['id']}` запущен: "
                f"{document['start']} — {document['end']}, "
                f"метрика {EXPERIMENT_METRICS[document['metric']][1]}."
            )
            print(f"Отмечать дни: `oura-copilot experiment log \"{document['name']}\" yes|no`")
        elif action == "log":
            log = log_experiment(
                store,
                args.name,
                adhered=args.adhered == "yes",
                day=args.day,
                note=args.note or "",
            )
            mark = "соблюдено" if log["adhered"] else "пропущено"
            print(f"{log['day']}: {mark}.")
        elif action == "stop":
            document = stop_experiment(store, args.name)
            print(f"Эксперимент `{document['id']}` остановлен.")
        elif action == "report":
            print(experiment_markdown(store, args.name))
        else:
            print(experiments_markdown(store))
    return 0


def cmd_detective(args: argparse.Namespace) -> int:
    with Store() as store:
        print(
            detective_markdown(
                store,
                days=args.days,
                day=args.day,
                include_weather=not args.no_weather,
                include_calendar=not args.no_calendar,
            )
        )
    return 0


def cmd_coach(args: argparse.Namespace) -> int:
    with Store() as store:
        plan = build_plan(store, day=args.day, sick=args.sick)
        if args.json:
            print(plan_json(plan))
        else:
            print(coach_markdown(plan))
        if args.ics or args.out:
            path = save_ics(plan, args.out)
            print(f"\nКалендарь: {path}")
    return 0


def cmd_weekly(args: argparse.Namespace) -> int:
    with Store() as store:
        text = weekly_markdown(store, days=args.days, use_llm=args.llm)
    print(text)
    if args.send:
        token = resolve_token()
        chat_id = resolve_chat_id()
        if not token or not chat_id:
            print(
                "Нет Telegram-конфига. Сначала `telegram setup`.",
                file=sys.stderr,
            )
            return 1
        TelegramAPI(token).send_rich_message(
            chat_id, text, reply_markup=REPLY_KEYBOARD
        )
        print("Отправлено в Telegram.")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    with Store() as store:
        print(ask_markdown(store, args.question))
    return 0


def cmd_pulse(args: argparse.Namespace) -> int:
    with Store() as store:
        print(pulse_markdown(store, hours=args.hours))
    return 0


def cmd_sleep(args: argparse.Namespace) -> int:
    with Store() as store:
        print(hypnogram_markdown(store, day=args.day))
    return 0


def cmd_breakdown(args: argparse.Namespace) -> int:
    with Store() as store:
        print(breakdown_markdown(store, day=args.day))
    return 0


def cmd_wrapped(args: argparse.Namespace) -> int:
    with Store() as store:
        stats = build_wrapped(store, days=args.days)
    print(wrapped_markdown(stats))
    return 0


def cmd_tag(args: argparse.Namespace) -> int:
    with Store() as store:
        document = add_tag(store, args.tag, day=args.day, note=args.note or "")
    print(f"Тег «{document['tag']}» добавлен на {document['day']}.")
    return 0


def cmd_untag(args: argparse.Namespace) -> int:
    with Store() as store:
        removed = remove_tag(store, args.tag, day=args.day)
    print("Тег удалён." if removed else "Такого тега нет.")
    return 0


def cmd_tags(args: argparse.Namespace) -> int:
    with Store() as store:
        print(tags_markdown(store, days=args.days))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    return serve(
        host=args.host,
        port=args.port,
        use_auth=not args.no_auth,
    )


def cmd_telegram(args: argparse.Namespace) -> int:
    action = args.telegram_action
    if action == "setup":
        save_token(args.token)
        save_chat_id(args.chat_id)
        try:
            TelegramAPI(args.token).set_my_commands()
        except TelegramError as exc:
            print(f"Команды не загрузились: {exc}", file=sys.stderr)
        print("Токен и chat ID сохранены в ~/.config/oura-copilot/.")
        return 0

    token = resolve_token(args.token)
    if not token:
        print(
            "Нет токена Telegram. Создай бота у @BotFather и запусти "
            "`oura-copilot telegram setup <token> <chat_id>`.",
            file=sys.stderr,
        )
        return 2

    if action == "id":
        print(whoami(token))
        return 0

    chat_id = resolve_chat_id(args.chat_id)
    if not chat_id:
        print(
            "Нет chat ID. Напиши боту /start, затем `oura-copilot telegram id` "
            "и сохрани ID через setup.",
            file=sys.stderr,
        )
        return 2

    try:
        if action == "run":
            return run_bot(token, chat_id, once=args.once)
        api = TelegramAPI(token)
        for chunk in split_message(telegram_text(args.text)):
            api.send_message(chat_id, chunk)
        print("Отправлено.")
        return 0
    except TelegramError as exc:
        print(f"Ошибка Telegram: {exc}", file=sys.stderr)
        return 1


def _send_telegram_markdown(text: str, label: str) -> bool:
    token = resolve_token()
    chat_id = resolve_chat_id()
    if not token or not chat_id:
        print(
            "Нет Telegram-конфига. Сначала `telegram setup`.",
            file=sys.stderr,
        )
        return False
    try:
        TelegramAPI(token).send_rich_message(
            chat_id, text, reply_markup=REPLY_KEYBOARD
        )
    except TelegramError as exc:
        print(f"Telegram: {exc}", file=sys.stderr)
        return False
    print(f"{label} отправлен в Telegram.")
    return True


def cmd_morning(args: argparse.Namespace) -> int:
    text, _ = _briefing_context(args)
    print(text)
    if args.telegram:
        _send_telegram_markdown(text, "Брифинг")
    if args.speak and not speak_text(text, voice=args.voice):
        print("Не удалось озвучить брифинг.", file=sys.stderr)
    if not args.no_diary:
        with Store() as store:
            path, _ = diary_for_day(store, day=args.day, use_llm=args.llm)
        print(f"Дневник: {path}")
    return 0


def cmd_evening(args: argparse.Namespace) -> int:
    with Store() as store:
        text = evening_markdown(store, include_weather=not args.no_weather)
    print(text)
    if args.telegram:
        _send_telegram_markdown(text, "Дайджест")
    return 0


def cmd_daemon(args: argparse.Namespace) -> int:
    if args.daemon_action == "status":
        print(daemon_status())
        return 0
    if args.daemon_action == "run":
        return run_loop(interval=args.interval, notify=args.notify)
    dry_run = args.dry_run or not args.notify
    alerts = tick(notify=args.notify, dry_run=dry_run)
    print(format_alerts(alerts))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oura-copilot",
        description=(
            "Локальный Oura Ring: OAuth, SQLite, отчёты, радар, прогноз, "
            "брифинг, дневник, Apple Health, daemon и MCP."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    auth = subparsers.add_parser("auth", help="Подключить Oura через OAuth2")
    auth.add_argument("--port", type=int, default=8765, help="Порт callback (default: 8765)")
    auth.add_argument(
        "--timeout", type=int, default=300, help="Сколько ждать callback, секунд"
    )
    auth.set_defaults(func=cmd_auth)

    logout = subparsers.add_parser("logout", help="Удалить локальный токен Oura")
    logout.set_defaults(func=cmd_logout)

    sync = subparsers.add_parser("sync", help="Забрать данные из Oura API в SQLite")
    sync.add_argument("--days", type=int, default=90, help="Сколько дней истории тянуть")
    sync.add_argument("--full", action="store_true", help="Игнорировать состояние sync")
    sync.add_argument(
        "--include-heart-rate",
        action="store_true",
        help="Добавить сырой пульс (много документов)",
    )
    sync.add_argument(
        "--hr-days", type=int, default=7, help="Сколько дней пульса тянуть"
    )
    sync.add_argument(
        "--endpoint",
        action="append",
        choices=sorted(ENDPOINT_NAMES),
        help="Синхронизировать только указанный endpoint (можно несколько раз)",
    )
    sync.set_defaults(func=cmd_sync)

    today = subparsers.add_parser("today", help="Сводка за последний день")
    today.add_argument("--day", help="Дата YYYY-MM-DD")
    today.set_defaults(func=cmd_today)

    week = subparsers.add_parser("week", help="Таблица за последние N дней")
    week.add_argument("--days", type=int, default=7)
    week.set_defaults(func=cmd_week)

    report = subparsers.add_parser("report", help="Markdown-отчёт за период")
    report.add_argument("--days", type=int, default=30)
    report.add_argument("--out", help="Сохранить в файл")
    report.set_defaults(func=cmd_report)

    trend_parser = subparsers.add_parser("trend", help="Тренд метрики")
    trend_parser.add_argument("metric", choices=sorted(METRICS))
    trend_parser.add_argument("--days", type=int, default=30)
    trend_parser.set_defaults(func=cmd_trend)

    status_parser = subparsers.add_parser("status", help="Статус токена и базы")
    status_parser.set_defaults(func=cmd_status)

    lang_parser = subparsers.add_parser(
        "lang", help="Show or switch the interface language"
    )
    lang_parser.add_argument("language", nargs="?", choices=SUPPORTED)
    lang_parser.set_defaults(func=cmd_lang)

    sql_parser = subparsers.add_parser("sql", help="Read-only SQL по локальной базе")
    sql_parser.add_argument("query")
    sql_parser.add_argument("--limit", type=int, default=50)
    sql_parser.set_defaults(func=cmd_sql)

    backup_parser = subparsers.add_parser(
        "backup", help="Сделать бэкап SQLite с ротацией"
    )
    backup_parser.add_argument("--dir", help="Папка для бэкапов")
    backup_parser.add_argument("--keep", type=int, default=14)
    backup_parser.set_defaults(func=cmd_backup)

    export_parser = subparsers.add_parser(
        "export", help="Экспорт документов в CSV или JSONL"
    )
    export_parser.add_argument("--out", required=True, help="Папка экспорта")
    export_parser.add_argument("--endpoint", help="Только один endpoint")
    export_parser.add_argument(
        "--format", choices=["csv", "jsonl"], default="csv"
    )
    export_parser.set_defaults(func=cmd_export)

    mcp_parser = subparsers.add_parser("mcp", help="Запустить MCP-сервер (stdio)")
    mcp_parser.set_defaults(func=cmd_mcp)

    radar_parser = subparsers.add_parser(
        "radar", help="Радар отклонений: HRV, пульс, температура, SpO2"
    )
    radar_parser.add_argument("--days", type=int, default=21)
    radar_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    radar_parser.set_defaults(func=cmd_radar)

    forecast_parser = subparsers.add_parser(
        "forecast", help="Цифровой двойник: прогноз сна и readiness"
    )
    forecast_parser.add_argument("--bedtime", help="Отбой HH:MM")
    forecast_parser.add_argument("--wake", help="Подъём HH:MM")
    forecast_parser.add_argument(
        "--need", type=float, default=8.0, help="Норма сна в часах (default: 8)"
    )
    forecast_parser.add_argument("--days", type=int, default=30)
    forecast_parser.set_defaults(func=cmd_forecast)

    brief_parser = subparsers.add_parser(
        "brief", help="Утренний брифинг: сон, readiness, погода, календарь"
    )
    brief_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    brief_parser.add_argument("--speak", action="store_true", help="Озвучить через say")
    brief_parser.add_argument("--voice", default="Milena", help="Голос macOS")
    brief_parser.add_argument("--no-weather", action="store_true")
    brief_parser.add_argument("--no-calendar", action="store_true")
    brief_parser.set_defaults(func=cmd_brief)

    diary_parser = subparsers.add_parser(
        "diary", help="Запись дня в Markdown (Obsidian)"
    )
    diary_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    diary_parser.add_argument("--llm", action="store_true", help="Добавить LLM-нарратив")
    diary_parser.add_argument("--stdout", action="store_true", help="Печатать Markdown")
    diary_parser.add_argument("--out", help="Путь к файлу")
    diary_parser.set_defaults(func=cmd_diary)

    health_import_parser = subparsers.add_parser(
        "health-import", help="Импорт Apple Health export.zip в SQLite"
    )
    health_import_parser.add_argument("path", help="export.zip или export.xml")
    health_import_parser.add_argument(
        "--replace",
        action="store_true",
        help="Удалить ранее импортированные дни перед загрузкой",
    )
    health_import_parser.set_defaults(func=cmd_health_import)

    health_parser = subparsers.add_parser(
        "health", help="Сводка импортированных данных Apple Health"
    )
    health_parser.add_argument("--days", type=int, default=7)
    health_parser.set_defaults(func=cmd_health)

    detective_parser = subparsers.add_parser(
        "detective", help="Лаговые корреляции: что на тебя влияет"
    )
    detective_parser.add_argument("--days", type=int, default=60)
    detective_parser.add_argument("--day", help="Разобрать конкретный день YYYY-MM-DD")
    detective_parser.add_argument("--no-weather", action="store_true")
    detective_parser.add_argument("--no-calendar", action="store_true")
    detective_parser.set_defaults(func=cmd_detective)

    coach_parser = subparsers.add_parser(
        "coach", help="План дня: тренировка, сон и причины"
    )
    coach_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    coach_parser.add_argument("--sick", action="store_true", help="Режим sick day")
    coach_parser.add_argument("--json", action="store_true", help="JSON вместо Markdown")
    coach_parser.add_argument("--ics", action="store_true", help="Сохранить .ics в Downloads")
    coach_parser.add_argument("--out", help="Путь к .ics")
    coach_parser.set_defaults(func=cmd_coach)

    weekly_parser = subparsers.add_parser(
        "weekly", help="Недельный разбор и фокус на следующую неделю"
    )
    weekly_parser.add_argument("--days", type=int, default=7)
    weekly_parser.add_argument("--llm", action="store_true", help="Добавить LLM-разбор")
    weekly_parser.add_argument("--send", action="store_true", help="Отправить в Telegram")
    weekly_parser.set_defaults(func=cmd_weekly)

    ask_parser = subparsers.add_parser("ask", help="Спросить свои данные по-русски")
    ask_parser.add_argument("question", help="Вопрос про сон, readiness, HRV, нагрузку")
    ask_parser.set_defaults(func=cmd_ask)

    pulse_parser = subparsers.add_parser("pulse", help="Сырой пульс и ночной покой")
    pulse_parser.add_argument("--hours", type=int, default=36)
    pulse_parser.set_defaults(func=cmd_pulse)

    sleep_parser = subparsers.add_parser("sleep", help="Гипнограмма ночи")
    sleep_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    sleep_parser.set_defaults(func=cmd_sleep)

    breakdown_parser = subparsers.add_parser(
        "breakdown", help="Из чего сложились readiness и сон"
    )
    breakdown_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    breakdown_parser.set_defaults(func=cmd_breakdown)

    wrapped_parser = subparsers.add_parser(
        "wrapped", help="Oura Wrapped: итоги за период"
    )
    wrapped_parser.add_argument("--days", type=int, default=30)
    wrapped_parser.set_defaults(func=cmd_wrapped)

    tag_parser = subparsers.add_parser("tag", help="Добавить локальный тег на день")
    tag_parser.add_argument("tag", help="Например: алкоголь, кофеин, горло")
    tag_parser.add_argument("--day", help="Дата YYYY-MM-DD (default: сегодня)")
    tag_parser.add_argument("--note", help="Заметка")
    tag_parser.set_defaults(func=cmd_tag)

    untag_parser = subparsers.add_parser("untag", help="Удалить локальный тег")
    untag_parser.add_argument("tag")
    untag_parser.add_argument("--day", help="Дата YYYY-MM-DD (default: сегодня)")
    untag_parser.set_defaults(func=cmd_untag)

    tags_parser = subparsers.add_parser("tags", help="Локальные теги за период")
    tags_parser.add_argument("--days", type=int, default=14)
    tags_parser.set_defaults(func=cmd_tags)

    experiment_parser = subparsers.add_parser(
        "experiment", help="Личная лаборатория: n-of-1 эксперименты"
    )
    experiment_sub = experiment_parser.add_subparsers(
        dest="experiment_action", required=False
    )
    experiment_start = experiment_sub.add_parser("start", help="Начать эксперимент")
    experiment_start.add_argument("name", help="Название, например «без кофе после 14:00»")
    experiment_start.add_argument(
        "--metric",
        choices=sorted(EXPERIMENT_METRICS),
        default="readiness",
        help="Метрика исхода (default: readiness)",
    )
    experiment_start.add_argument("--days", type=int, default=21)
    experiment_start.add_argument("--hypothesis", help="Гипотеза в свободной форме")
    experiment_start.add_argument("--start", help="Дата старта YYYY-MM-DD")
    experiment_start.set_defaults(func=cmd_experiment)

    experiment_log = experiment_sub.add_parser("log", help="Отметить день")
    experiment_log.add_argument("name", help="Название или ID эксперимента")
    experiment_log.add_argument(
        "adhered", choices=["yes", "no"]
    )
    experiment_log.add_argument("--day", help="Дата YYYY-MM-DD (default: сегодня)")
    experiment_log.add_argument("--note", help="Заметка")
    experiment_log.set_defaults(func=cmd_experiment)

    experiment_stop = experiment_sub.add_parser("stop", help="Остановить эксперимент")
    experiment_stop.add_argument("name")
    experiment_stop.set_defaults(func=cmd_experiment)

    experiment_report_parser = experiment_sub.add_parser(
        "report", help="Отчёт по эксперименту"
    )
    experiment_report_parser.add_argument("name")
    experiment_report_parser.set_defaults(func=cmd_experiment)

    experiment_list = experiment_sub.add_parser("list", help="Список экспериментов")
    experiment_list.set_defaults(func=cmd_experiment)

    experiment_parser.set_defaults(func=cmd_experiment)

    telegram_parser = subparsers.add_parser(
        "telegram", help="Telegram-бот: брифинг, алерты, теги, эксперименты"
    )
    telegram_sub = telegram_parser.add_subparsers(
        dest="telegram_action", required=True
    )
    telegram_setup = telegram_sub.add_parser("setup", help="Сохранить токен и chat ID")
    telegram_setup.add_argument("token", help="Токен от @BotFather")
    telegram_setup.add_argument("chat_id", help="Твой chat ID")
    telegram_setup.set_defaults(func=cmd_telegram)

    telegram_id = telegram_sub.add_parser("id", help="Показать chat ID из getUpdates")
    telegram_id.add_argument("--token")
    telegram_id.set_defaults(func=cmd_telegram)

    telegram_run = telegram_sub.add_parser("run", help="Long polling")
    telegram_run.add_argument("--token")
    telegram_run.add_argument("--chat-id")
    telegram_run.add_argument("--once", action="store_true", help="Один проход и выход")
    telegram_run.set_defaults(func=cmd_telegram)

    telegram_send = telegram_sub.add_parser("send", help="Отправить сообщение")
    telegram_send.add_argument("text")
    telegram_send.add_argument("--token")
    telegram_send.add_argument("--chat-id")
    telegram_send.set_defaults(func=cmd_telegram)

    serve_parser = subparsers.add_parser(
        "serve", help="Локальный кокпит: PWA-дашборд и HTTP API"
    )
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8787)
    serve_parser.add_argument(
        "--no-auth",
        action="store_true",
        help="Отключить токен (только для доверенной машины)",
    )
    serve_parser.set_defaults(func=cmd_serve)

    morning_parser = subparsers.add_parser(
        "morning", help="Брифинг + дневник одной командой"
    )
    morning_parser.add_argument("--day", help="Дата YYYY-MM-DD")
    morning_parser.add_argument("--voice", default="Milena", help="Голос macOS")
    morning_parser.add_argument("--llm", action="store_true", help="LLM-дневник")
    morning_parser.add_argument("--no-speak", dest="speak", action="store_false")
    morning_parser.add_argument("--no-diary", action="store_true")
    morning_parser.add_argument("--no-weather", action="store_true")
    morning_parser.add_argument("--no-calendar", action="store_true")
    morning_parser.add_argument(
        "--telegram", action="store_true", help="Отправить брифинг в Telegram"
    )
    morning_parser.set_defaults(func=cmd_morning, speak=True)

    evening_parser = subparsers.add_parser(
        "evening", help="Вечерний дайджест и план на завтра"
    )
    evening_parser.add_argument(
        "--telegram", action="store_true", help="Отправить дайджест в Telegram"
    )
    evening_parser.add_argument(
        "--no-weather", action="store_true", help="Без погоды на завтра"
    )
    evening_parser.set_defaults(func=cmd_evening)

    daemon_parser = subparsers.add_parser(
        "daemon", help="Фоновый агент: правила, уведомления, действия"
    )
    daemon_sub = daemon_parser.add_subparsers(
        dest="daemon_action", required=True
    )
    daemon_tick = daemon_sub.add_parser("tick", help="Один проход правил")
    daemon_tick.add_argument(
        "--notify", action="store_true", help="Отправить уведомления и записать state"
    )
    daemon_tick.add_argument("--dry-run", action="store_true")
    daemon_tick.set_defaults(func=cmd_daemon)

    daemon_run = daemon_sub.add_parser("run", help="Постоянный цикл")
    daemon_run.add_argument("--interval", type=int, default=300)
    daemon_run.add_argument(
        "--notify", dest="notify", action="store_true", help="Отправлять уведомления"
    )
    daemon_run.add_argument(
        "--no-notify", dest="notify", action="store_false", help="Только логи"
    )
    daemon_run.set_defaults(func=cmd_daemon, notify=True)

    daemon_status_parser = daemon_sub.add_parser("status", help="Состояние daemon")
    daemon_status_parser.set_defaults(func=cmd_daemon)

    _localize_parser(parser)
    return parser


def _localize_parser(parser: argparse.ArgumentParser) -> None:
    """Localize argparse text before it wraps lines for --help output."""
    if parser.description:
        parser.description = localize(parser.description)
    if parser.epilog:
        parser.epilog = localize(parser.epilog)
    for action in parser._actions:
        if action.help:
            action.help = localize(action.help)
        if isinstance(action.metavar, str):
            action.metavar = localize(action.metavar)
        if isinstance(action, argparse._SubParsersAction):
            for choice in action._choices_actions:
                if choice.help:
                    choice.help = localize(choice.help)
            for subparser in action.choices.values():
                _localize_parser(subparser)


class _LocalizedStream:
    """stdout/stderr wrapper that localizes each complete write chunk."""

    def __init__(self, stream) -> None:
        self._stream = stream

    def write(self, data: str) -> int:
        if not isinstance(data, str):
            data = str(data)
        self._stream.write(localize(data))
        return len(data)

    def flush(self) -> None:
        self._stream.flush()

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


def _install_localized_stdio() -> None:
    if getattr(sys.stdout, "_oura_localized", False):
        return
    if sys.stdout is not None:
        sys.stdout = _LocalizedStream(sys.stdout)  # type: ignore[assignment]
        sys.stdout._oura_localized = True  # type: ignore[attr-defined]
    if sys.stderr is not None:
        sys.stderr = _LocalizedStream(sys.stderr)  # type: ignore[assignment]
        sys.stderr._oura_localized = True  # type: ignore[attr-defined]


def main(argv: list[str] | None = None) -> int:
    _install_localized_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except OuraAuthError as exc:
        print(f"Ошибка авторизации: {exc}", file=sys.stderr)
        return 2
    except OuraAPIError as exc:
        print(f"Ошибка Oura API: {exc}", file=sys.stderr)
        return 1
    except (ValueError, FileNotFoundError, sqlite3.Error) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nПрервано.", file=sys.stderr)
        return 130
