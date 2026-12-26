from __future__ import annotations

import csv
import difflib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import ARCHIVE_DIR, ITERATION_LOG_DIR, METRICS_DIR, SPRINT_STATUS_PATH
from .news_fetcher import NewsItem

BJT = timezone(timedelta(hours=8))

STRATEGY_BUCKETS: tuple[dict[str, str], ...] = (
    {
        "id": "fresh_hot",
        "name": "A·新鲜热点（0-3小时抢第一棒）",
        "guidance": "抢过去 0-3 小时刚爆的新政、突发民生或财经异动，第一时间用生活画面与具体算账翻译，绝不晚发捡剩饭。",
    },
    {
        "id": "lingering_hot",
        "name": "B·余温热点换切角（3-15天未散大事件）",
        "guidance": "挑选最近 3-15 天全网仍在吵、情绪没散的大热点，避开已经被写烂的正面通稿，专切一个被忽略的细分群体或隐藏账本。",
    },
    {
        "id": "evergreen_pain",
        "name": "C·常青民生老痛点（不靠新闻随时打）",
        "guidance": "直击 30-55 岁常青贴身痛点（物业车位、医保社保养老账、油电保费5年账、商超消费溢价、中年照护与实体职场），靠实账与强立场拉爆评论。",
    },
    {
        "id": "fallen_bluechip",
        "name": "D·昔日大牛股跌落神坛（强反差复盘）",
        "guidance": "专攻人人听过的昔日超级白马股/行业茅：峰值市值 vs 现值、巅峰股价 vs 现价、财报变脸与商业护城河崩塌的硬核复盘（严禁荐股/预测点位/买卖建议）。",
    },
)


def get_strategy_bucket(bucket_id: str) -> dict[str, str]:
    for b in STRATEGY_BUCKETS:
        if b["id"] == bucket_id:
            return b
    return STRATEGY_BUCKETS[0]


def pick_next_strategy_bucket(prev_bucket_id: str = "", hour_bjt: int = 0) -> dict[str, str]:
    """Rotate strategy bucket cleanly when the prior hour did not produce a viral hit."""
    ids = [b["id"] for b in STRATEGY_BUCKETS]
    if prev_bucket_id in ids:
        idx = (ids.index(prev_bucket_id) + 1) % len(STRATEGY_BUCKETS)
        return STRATEGY_BUCKETS[idx]
    return STRATEGY_BUCKETS[hour_bjt % len(STRATEGY_BUCKETS)]


def append_iteration_log(event: dict[str, Any], log_dir: Path = ITERATION_LOG_DIR) -> Path:
    """Append one permanent, auditable iteration/experiment record to data/iteration_log/YYYY-MM.jsonl."""
    now_bjt = datetime.now(BJT)
    date_str = str(event.get("date") or now_bjt.strftime("%Y-%m-%d"))
    month_str = date_str[:7]
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{month_str}.jsonl"
    record = {
        "timestamp_bjt": now_bjt.isoformat(timespec="seconds"),
        "date": date_str,
        **event,
    }
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return log_path

DAILY_TARGET_TOTAL = 40
DAILY_HARD_CAP = 60
DAILY_LONG_TARGET = 24
DAILY_FLASH_TARGET = 16
SPRINT_TARGET_TOTAL = 52
SPRINT_LONG_TARGET = 30
SPRINT_FLASH_TARGET = 22
LEDGER_HOT_LIMIT = 1500

VIRAL_MIN_READS = 10000
VIRAL_MIN_IMPRESSIONS = 50000
VIRAL_MIN_COMMENTS = 50
RISING_MIN_READS = 3000
RISING_MIN_IMPRESSIONS = 15000
RISING_MIN_COMMENTS = 15

METRICS_FIELDNAMES: tuple[str, ...] = (
    "issue_number",
    "date",
    "slot_id",
    "mode",
    "track",
    "author",
    "title",
    "structure_type",
    "output_file",
    "issue_url",
    "published_to_toutiao",
    "impressions",
    "reads",
    "ctr",
    "likes",
    "comments",
    "favorites",
    "shares",
    "review_notes",
    "updated_by",
    "strategy_bucket",
    "toutiao_content_id", "published_at", "measured_at", "published_title",
)


def post_day_dir(posts_dir: Path, date_str: str) -> Path:
    """Return monthly-nested daily post directory: posts/YYYY-MM/YYYY-MM-DD."""
    month_str = date_str[:7]
    return posts_dir / month_str / date_str

LONG_SLOTS: tuple[tuple[int, int], ...] = (
    (9, 0), (9, 30), (10, 0), (10, 30), (11, 0), (11, 30),
    (12, 0), (12, 30), (13, 0), (13, 30), (14, 0), (14, 30),
    (15, 0), (15, 30), (16, 0), (16, 30), (17, 0), (17, 30),
    (18, 0), (18, 30), (19, 0), (19, 30), (20, 0), (20, 30),
)
FLASH_SLOTS: tuple[tuple[int, int], ...] = (
    (7, 20), (8, 20), (9, 20), (10, 20), (11, 20), (12, 20),
    (13, 20), (14, 20), (15, 20), (16, 20), (17, 20), (18, 20),
    (19, 20), (20, 20), (21, 20), (22, 20),
)


def _parse_int_metric(val: str) -> int | None:
    raw = str(val if val is not None else "").strip()
    if re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", raw):
        return int(raw.replace(",", ""))
    return None


def _bjt_stamp(value: str) -> str:
    if not value:
        return ""
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=BJT)).astimezone(BJT).isoformat()


def summarize_day_metrics(date_str: str, metrics_dir: Path = METRICS_DIR) -> dict[str, Any]:
    """Read published works by Beijing publication date, including carried-over drafts."""
    summary = dict(date=date_str, total_rows=0, published_count=0, measured_count=0,
                   complete_count=0, max_reads=0, max_impressions=0, max_comments=0,
                   viral_hit=None, rising_hit=None)
    best_viral = best_rising = None
    best_viral_score = best_rising_score = -1
    works = {}
    for path in sorted(metrics_dir.glob("????-??.csv")):
        with path.open(encoding="utf-8-sig", newline="") as f:
            for i, row in enumerate(csv.DictReader(f)):
                if row.get("date") == date_str:
                    summary["total_rows"] += 1
                if (row.get("published_to_toutiao") or "").strip().lower() not in ("yes","true","1","是","已发布"):
                    continue
                pub = (row.get("published_at") or "").strip()
                day = _bjt_stamp(pub)[:10] if pub else row.get("date")
                if day != date_str:
                    continue
                key = (row.get("toutiao_content_id") or "").strip() or (path, i)
                when = _bjt_stamp(row.get("measured_at"))
                if key not in works or when >= works[key][0]:
                    works[key] = (when, row)

    summary["published_count"] = len(works)
    for _, row in works.values():
        metrics = [_parse_int_metric(row.get(k)) for k in ("reads", "impressions", "comments")]
        if all(n is None for n in metrics):
            continue
        summary["measured_count"] += 1
        if all(n is not None for n in metrics):
            summary["complete_count"] += 1
        reads, impressions, comments = (n or 0 for n in metrics)
        if row.get("published_title"):
            row["title"] = row["published_title"]
        summary["max_reads"] = max(summary["max_reads"], reads)
        summary["max_impressions"] = max(summary["max_impressions"], impressions)
        summary["max_comments"] = max(summary["max_comments"], comments)

        score = reads * 5 + impressions + comments * 200
        if reads >= VIRAL_MIN_READS or impressions >= VIRAL_MIN_IMPRESSIONS or comments >= VIRAL_MIN_COMMENTS:
            if score > best_viral_score:
                best_viral_score = score
                best_viral = dict(row)
        elif reads >= RISING_MIN_READS or impressions >= RISING_MIN_IMPRESSIONS or comments >= RISING_MIN_COMMENTS:
            if score > best_rising_score:
                best_rising_score = score
                best_rising = dict(row)

    summary["viral_hit"] = best_viral
    summary["rising_hit"] = best_rising
    return summary


def check_day_viral_hit(date_str: str, metrics_dir: Path = METRICS_DIR) -> dict[str, Any] | None:
    """Inspect Muse-populated data/metrics/YYYY-MM.csv for any viral hit on `date_str`."""
    return summarize_day_metrics(date_str, metrics_dir=metrics_dir).get("viral_hit")


def load_sprint_status(date_str: str, path: Path = SPRINT_STATUS_PATH) -> dict[str, Any]:
    default = {
        "date": date_str,
        "mode": "normal",
        "sprint_active": False,
        "manual_sprint": False,
        "winner_title": "",
        "winner_issue": "",
        "rising_title": "",
        "rising_issue": "",
        "reason": "",
    }
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if str(data.get("date") or "") != date_str:
            return default
        return {**default, **data}
    except Exception:
        return default


def save_sprint_status(status: dict[str, Any], path: Path = SPRINT_STATUS_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def effective_daily_targets(date_str: str, path: Path = SPRINT_STATUS_PATH) -> tuple[int, int, int]:
    """Return (total_target, long_target, flash_target), auto-expanded when 16:00 viral sprint is active."""
    st = load_sprint_status(date_str, path=path)
    if st.get("sprint_active"):
        return SPRINT_TARGET_TOTAL, SPRINT_LONG_TARGET, SPRINT_FLASH_TARGET
    return DAILY_TARGET_TOTAL, DAILY_LONG_TARGET, DAILY_FLASH_TARGET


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
    data["entries"] = data.get("entries", [])[-LEDGER_HOT_LIMIT:]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _extract_entry_date(entry: dict[str, Any]) -> str:
    created_at = str(entry.get("created_at") or "").strip()
    if len(created_at) >= 10 and created_at[4] == "-" and created_at[7] == "-":
        return created_at[:10]
    slot_id = str(entry.get("slot_id") or "").strip()
    if len(slot_id) >= 10 and slot_id[4] == "-" and slot_id[7] == "-":
        return slot_id[:10]
    return datetime.now(BJT).strftime("%Y-%m-%d")


def _extract_issue_number(issue_url: str) -> str:
    url = (issue_url or "").strip().rstrip("/")
    if not url:
        return ""
    tail = url.split("/")[-1]
    return tail if tail.isdigit() else ""


def append_archive_entry(entry: dict[str, Any], archive_dir: Path = ARCHIVE_DIR) -> Path:
    """Permanently append or update an entry in data/archive/YYYY-MM.jsonl (never truncated)."""
    date_str = _extract_entry_date(entry)
    month_str = date_str[:7]
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"{month_str}.jsonl"

    rows: list[dict[str, Any]] = []
    if archive_path.exists():
        for raw in archive_path.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if raw:
                rows.append(json.loads(raw))

    entry_key = (
        str(entry.get("issue_url") or "").strip(),
        str(entry.get("output_file") or "").strip(),
        str(entry.get("slot_id") or "").strip(),
        str(entry.get("title") or "").strip(),
    )
    replaced = False
    for idx, existing in enumerate(rows):
        ex_issue = str(existing.get("issue_url") or "").strip()
        ex_file = str(existing.get("output_file") or "").strip()
        if (entry_key[0] and ex_issue == entry_key[0]) or (entry_key[1] and ex_file == entry_key[1]):
            rows[idx] = dict(entry)
            replaced = True
            break
    if not replaced:
        rows.append(dict(entry))

    archive_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )
    return archive_path


def sync_metrics_row(entry: dict[str, Any], metrics_dir: Path = METRICS_DIR) -> Path:
    """Register article metadata in data/metrics/YYYY-MM.csv while preserving any Muse-filled metrics."""
    date_str = _extract_entry_date(entry)
    month_str = date_str[:7]
    metrics_dir.mkdir(parents=True, exist_ok=True)
    csv_path = metrics_dir / f"{month_str}.csv"

    rows: list[dict[str, str]] = []
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append({k: (row.get(k) or "") for k in METRICS_FIELDNAMES})

    issue_url = str(entry.get("issue_url") or "").strip()
    issue_num = _extract_issue_number(issue_url)
    output_file = str(entry.get("output_file") or "").strip()

    meta_updates = {
        "issue_number": issue_num,
        "date": date_str,
        "slot_id": str(entry.get("slot_id") or "").strip(),
        "mode": str(entry.get("mode") or "").strip(),
        "track": str(entry.get("track") or "").strip(),
        "author": str(entry.get("author") or "").strip(),
        "title": str(entry.get("title") or entry.get("topic") or "").strip(),
        "output_file": output_file,
        "issue_url": issue_url,
        "strategy_bucket": str(entry.get("strategy_bucket") or "").strip(),
    }

    matched = False
    for row in rows:
        if (issue_num and row["issue_number"] == issue_num) or (
            issue_url and row["issue_url"] == issue_url
        ) or (output_file and row["output_file"] == output_file):
            # Update structural link metadata only; never overwrite Muse-filled performance metrics.
            for k, v in meta_updates.items():
                if v:
                    row[k] = v
            matched = True
            break

    if not matched:
        new_row = {k: "" for k in METRICS_FIELDNAMES}
        new_row.update(meta_updates)
        rows.append(new_row)

    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(METRICS_FIELDNAMES))
        writer.writeheader()
        writer.writerows(rows)

    return csv_path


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
    strategy_bucket: str = "",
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
            "strategy_bucket": strategy_bucket,
        }
    )
