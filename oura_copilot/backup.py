from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .config import data_dir, db_path
from .db import Store
from .util import local_now


def default_backup_dir() -> Path:
    return data_dir() / "backups"


def _timestamp() -> str:
    return local_now().strftime("%Y%m%d-%H%M%S")


def create_backup(
    destination: Path | None = None,
    keep: int = 14,
) -> Path:
    source = db_path()
    if not source.exists():
        raise FileNotFoundError(f"База не найдена: {source}")
    target_dir = destination or default_backup_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"oura-{_timestamp()}.db"
    with Store() as store, sqlite3.connect(target) as destination_db:
        store.conn.backup(destination_db)
    prune_backups(target_dir, keep=keep)
    return target


def prune_backups(directory: Path, keep: int = 14) -> list[Path]:
    if keep < 1:
        return []
    backups = sorted(directory.glob("oura-*.db"))
    stale = backups[:-keep] if len(backups) > keep else []
    for path in stale:
        try:
            path.unlink()
        except OSError:
            pass
    return stale


def _flat(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def export_documents(
    out_dir: Path,
    endpoint: str | None = None,
    fmt: str = "csv",
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    with Store() as store:
        endpoints = [endpoint] if endpoint else sorted(store.counts())
        written: list[Path] = []
        for name in endpoints:
            documents = store.documents_for(name)
            if not documents:
                continue
            path = out_dir / f"{name}.{fmt}"
            if fmt == "jsonl":
                with path.open("w", encoding="utf-8") as handle:
                    for document in documents:
                        handle.write(json.dumps(document, ensure_ascii=False) + "\n")
            else:
                fields = sorted(
                    {key for document in documents for key in document.keys()}
                )
                with path.open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=fields)
                    writer.writeheader()
                    for document in documents:
                        writer.writerow(
                            {key: _flat(document.get(key)) for key in fields}
                        )
            written.append(path)
        return written


def format_backup_result(path: Path) -> str:
    size = path.stat().st_size / 1024
    return f"Бэкап: {path} ({size:.0f} КБ)"


def format_export_result(paths: Iterable[Path], out_dir: Path) -> str:
    items = list(paths)
    if not items:
        return "Нечего экспортировать: в базе нет документов."
    return (
        f"Экспортировано {len(items)} endpoint'ов в {out_dir}:\n"
        + "\n".join(f"  {path.name}" for path in items)
    )
