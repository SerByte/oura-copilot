from __future__ import annotations

from datetime import timedelta
from typing import Any

from .db import Store
from .util import iso_now, local_today, parse_date


TAG_ENDPOINT = "local_tag"


def add_tag(
    store: Store,
    tag: str,
    day: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    name = tag.strip().lstrip("#")
    if not name:
        raise ValueError("Тег не может быть пустым")
    target = parse_date(day) if day else local_today()
    document = {
        "id": f"{target.isoformat()}:{name.casefold()}",
        "day": target.isoformat(),
        "tag": name,
        "note": note.strip(),
        "created_at": iso_now(),
    }
    store.upsert_documents(TAG_ENDPOINT, [document])
    return document


def remove_tag(store: Store, tag: str, day: str | None = None) -> bool:
    name = tag.strip().lstrip("#")
    target = parse_date(day) if day else local_today()
    document_id = f"{target.isoformat()}:{name.casefold()}"
    return store.delete_document(TAG_ENDPOINT, document_id)


def tags_by_day(store: Store, since: str | None = None) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for document in store.documents_for(TAG_ENDPOINT, since):
        day = document.get("day")
        tag = document.get("tag")
        if not day or not tag:
            continue
        result.setdefault(str(day), []).append(str(tag))
    for values in result.values():
        values.sort(key=str.casefold)
    return result


def recent_tags(store: Store, days: int = 14) -> list[tuple[str, str]]:
    since = (local_today() - timedelta(days=max(1, days) - 1)).isoformat()
    entries: list[tuple[str, str]] = []
    for document in store.documents_for(TAG_ENDPOINT, since):
        day = document.get("day")
        tag = document.get("tag")
        if day and tag:
            entries.append((str(day), str(tag)))
    entries.sort(reverse=True)
    return entries


def tags_markdown(store: Store, days: int = 14) -> str:
    entries = recent_tags(store, days=days)
    if not entries:
        return (
            "Локальных тегов пока нет.\n\n"
            "Добавить: `oura-copilot tag алкоголь --note \"2 бокала\"`."
        )
    lines = [f"**Теги за {days} дн.**", ""]
    lines += [f"- {day}: {tag}" for day, tag in entries]
    return "\n".join(lines)
