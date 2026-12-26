from __future__ import annotations

import difflib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .news_fetcher import NewsItem

BJT = timezone(timedelta(hours=8))

DAILY_TARGET_TOTAL = 25
DAILY_HARD_CAP = 30
DAILY_LONG_TARGET = 16
DAILY_FLASH_TARGET = 9

LONG_SLOTS: tuple[tuple[int, int], ...] = (
    (7, 0), (8, 0), (9, 0), (10, 0), (11, 0), (12, 0),
    (13, 0), (14, 0), (15, 0), (16, 0), (17, 0), (18, 0),
    (19, 0), (20, 0), (21, 0), (22, 0),
)
FLASH_SLOTS: tuple[tuple[int, int], ...] = (
    (8, 20), (10, 20), (12, 20), (14, 20), (16, 20),
    (18, 20), (19, 20), (20, 20), (22, 20),
)


def count_day_entries(ledger: dict[str, Any], date_str: str) -> tuple[int, int, int]:
    """Return (total, long_count, flash_count) for entries belonging to `date_str` (YYYY-MM-DD, BJT)."""
    n_long = 0
    n_flash = 0
    for entry in ledger.get("entries", []):
        created_at = str(entry.get("created_at", ""))
        slot_id = str(entry.get("slot_id", ""))
        if created_at.startswith(date_str) or slot_id.startswith(f"{date_str}:"):
            if entry.get("mode") == "long":
                n_long += 1
            else:
                n_flash += 1
    return n_long + n_flash, n_long, n_flash


def compute_slot_id(mode: str, now_bjt: datetime) -> str:
    """Map current Beijing timestamp to its scheduled slot (shared by local Antigravity and cloud GitHub Actions)."""
    slots = LONG_SLOTS if mode == "long" else FLASH_SLOTS
    now_mins = now_bjt.hour * 60 + now_bjt.minute
    # Anchor to the latest slot that has already started (with 3-minute early-fire tolerance),
    # so local :00/:30 and cloud :15/:45 (or local :20 and cloud :35, even with runner delay) share one exact slot_id.
    eligible = [s for s in slots if (s[0] * 60 + s[1]) <= now_mins + 3]
    hour, minute = eligible[-1] if eligible else slots[0]
    if mode == "flash" or minute == 0:
        slot_key = f"{hour:02d}"
    else:
        slot_key = f"{hour:02d}{minute:02d}"
    return f"{now_bjt.strftime('%Y-%m-%d')}:{mode}:{slot_key}"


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
    data["entries"] = data.get("entries", [])[-600:]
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
