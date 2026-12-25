from __future__ import annotations

import difflib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .news_fetcher import NewsItem

BJT = timezone(timedelta(hours=8))

LONG_SLOTS = (7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21)
FLASH_SLOTS = (8, 10, 12, 14, 16, 18, 20, 22)


def compute_slot_id(mode: str, now_bjt: datetime) -> str:
    """Map current Beijing timestamp to its nearest scheduled slot (shared by local Antigravity and cloud GitHub Actions)."""
    slots = LONG_SLOTS if mode == "long" else FLASH_SLOTS
    # Snap to nearest slot hour so local :00 and cloud :15 (or local :20 and cloud :35) share the exact same slot_id
    nearest_hour = min(slots, key=lambda h: abs((now_bjt.hour + now_bjt.minute / 60.0) - h))
    return f"{now_bjt.strftime('%Y-%m-%d')}:{mode}:{nearest_hour:02d}"


def is_slot_done(ledger: dict[str, Any], slot_id: str) -> dict[str, Any] | None:
    for entry in reversed(ledger.get("entries", [])):
        if entry.get("slot_id") == slot_id:
            return entry
    return None


def _normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", (text or "").lower())


def load_ledger(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "entries": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save_ledger(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data["entries"] = data.get("entries", [])[-400:]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def recent_entries(ledger: dict[str, Any], days: int = 7) -> list[dict[str, Any]]:
    cutoff = datetime.now(BJT) - timedelta(days=days)
    recent: list[dict[str, Any]] = []
    for entry in ledger.get("entries", []):
        ts = entry.get("created_at", "")
        try:
            dt = datetime.fromisoformat(ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BJT)
            if dt >= cutoff:
                recent.append(entry)
        except ValueError:
            recent.append(entry)
    return recent


def is_similar_topic(candidate_title: str, existing_title: str, threshold: float = 0.58) -> bool:
    a = _normalize(candidate_title)
    b = _normalize(existing_title)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= threshold


def filter_fresh_news(items: list[NewsItem], ledger: dict[str, Any], lookback_days: int = 7) -> list[NewsItem]:
    entries = recent_entries(ledger, days=lookback_days)
    used_urls: set[str] = set()
    used_titles: list[str] = []
    for e in entries:
        used_urls.update(e.get("source_urls", []))
        if e.get("topic"):
            used_titles.append(e["topic"])
        if e.get("title"):
            used_titles.append(e["title"])

    fresh: list[NewsItem] = []
    for item in items:
        if item.url in used_urls:
            continue
        if any(is_similar_topic(item.title, old) for old in used_titles):
            continue
        fresh.append(item)
    return fresh


def record_entry(
    ledger: dict[str, Any],
    *,
    slot_id: str,
    author: str,
    mode: str,
    track: str,
    topic: str,
    title: str,
    source_urls: list[str],
    output_file: str,
    emailed: bool,
) -> None:
    ledger.setdefault("entries", []).append(
        {
            "created_at": datetime.now(BJT).isoformat(timespec="seconds"),
            "slot_id": slot_id,
            "author": author,
            "mode": mode,
            "track": track,
            "topic": topic,
            "title": title,
            "source_urls": source_urls,
            "output_file": output_file,
            "emailed": emailed,
        }
    )
