"""Daily operations CLI for the Toutiao hub-and-spoke workflow:
- Label the current pipeline conversation with today's BJT date
- Auto-archive pipeline conversations after the final nightly run (22:00 / 22:20) to prevent context bloat
- Generate & publish a nightly Daily Digest GitHub Issue for 3-minute review in the Master Console
- Update an existing GitHub Issue cleanly after single-article edits
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import ITERATION_LOG_DIR, LEDGER_PATH, METRICS_DIR, POSTS_DIR, ROOT_DIR, SPRINT_STATUS_PATH, load_config
from .dedup import (
    STRATEGY_BUCKETS,
    VIRAL_MIN_COMMENTS,
    VIRAL_MIN_IMPRESSIONS,
    VIRAL_MIN_READS,
    _bjt_stamp,
    _parse_int_metric,
    append_iteration_log,
    get_strategy_bucket,
    load_ledger,
    load_sprint_status,
    pick_next_strategy_bucket,
    post_day_dir,
    save_sprint_status,
    summarize_day_metrics,
)
from .github_publisher import create_github_issue, infer_model_label

BJT = timezone(timedelta(hours=8))

PROTECTED_PINNED_CONVERSATIONS = {
    "2ae3eac1-052c-4196-92ec-2d0010a0e524",  # 📌 头条总控复盘（主对话）
    "8947d25b-be0d-4f49-90f6-69fac0891a18",  # ✏️ 头条实时改稿（单篇精修）
}


def _update_conversation_annotations(conversation_id: str, annotations: dict[str, Any]) -> bool:
    if not conversation_id or conversation_id in PROTECTED_PINNED_CONVERSATIONS:
        return False
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "localhost:5387"
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
    payload = json.dumps({"conversationId": conversation_id, "annotations": annotations}).encode("utf-8")
    req = urllib.request.Request(
        f"http://{addr}/product.v1.ConversationService/UpdateConversation",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=5) as resp:
            resp.read()
        return True
    except Exception as exc:
        print(f"[daily_ops] UpdateConversation skipped: {exc}")
        return False


def build_daily_digest_markdown(ledger: dict[str, Any], date_str: str) -> tuple[str, int, int]:
    """Render a concise daily digest for all entries created on `date_str` (YYYY-MM-DD, BJT)."""
    day_entries = [
        e
        for e in ledger.get("entries", [])
        if str(e.get("created_at", "")).startswith(date_str)
        or str(e.get("slot_id", "")).startswith(f"{date_str}:")
    ]
    longs = [e for e in day_entries if e.get("mode") == "long"]
    flashes = [e for e in day_entries if e.get("mode") != "long"]

    def _fmt_rows(entries: list[dict[str, Any]]) -> str:
        if not entries:
            return "- （今日暂无记录）"
        lines: list[str] = []
        for idx, e in enumerate(entries, 1):
            issue_url = str(e.get("issue_url") or "").strip()
            issue_tag = f"[#{issue_url.rstrip('/').split('/')[-1]}]({issue_url})" if issue_url else "（无链接）"
            track = "AI科技" if e.get("track") == "ai" else ("股市复盘" if e.get("track") == "stock" else "财经民生")
            author = infer_model_label(str(e.get("author", ""))).replace("模型:", "")
            slot = str(e.get("slot_id", "")).split(":")[-1]
            title = str(e.get("title") or e.get("topic") or "未命名").strip()
            lines.append(f"{idx}. `{slot}`｜`{track}`｜`{author}`｜{issue_tag} **{title}**")
        return "\n".join(lines)

    body = (
        f"# {date_str} 今日头条产出复盘看板\n\n"
        f"- **今日总产出**：**{len(day_entries)} 篇**（深度长文 **{len(longs)} 篇** + 热点微头条 **{len(flashes)} 篇**）\n"
        f"- **分总复盘用法**：把今天发到头条后表现最好的 2 篇和最差的 2 篇截图，直接丢进 **「📌 头条总控复盘（主对话）」**，我会自动把规律写入 `data/viral_playbook.md`，明天本机 + 云端 40 篇立刻同步进化。\n"
        f"- **单篇精改用法**：想改哪篇，直接把下面的 `#编号` 和修改要求发给 **「✏️ 头条实时改稿（单篇精修）」**。\n\n"
        f"## 深度长文（{len(longs)} 篇）\n\n"
        f"{_fmt_rows(longs)}\n\n"
        f"## 热点微头条（{len(flashes)} 篇）\n\n"
        f"{_fmt_rows(flashes)}\n"
    )
    return body, len(longs), len(flashes)


DIGEST_PUBLISHED_MARKER = "<!-- digest-issue-published -->"


def publish_daily_digest(date_str: str, *, push_git: bool = False, skip_if_exists: bool = False) -> Path | None:
    out_dir = post_day_dir(POSTS_DIR, date_str)
    digest_path = out_dir / "DAILY_DIGEST.md"
    if skip_if_exists and digest_path.exists() and DIGEST_PUBLISHED_MARKER in digest_path.read_text(encoding="utf-8"):
        print(f"[daily_ops] daily digest issue already published: {digest_path}")
        return None

    ledger = load_ledger(LEDGER_PATH)
    body, n_long, n_flash = build_daily_digest_markdown(ledger, date_str)
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = load_config()
    issue_title = f"[每日复盘看板] {date_str} 共产出 {n_long + n_flash} 篇（长文 {n_long} + 微头条 {n_flash}）"
    issue_url = create_github_issue(
        cfg.github,
        issue_title=issue_title,
        issue_body=body,
        labels=["每日复盘"],
        repo_dir=ROOT_DIR,
    )
    digest_path.write_text(f"{body}\n{DIGEST_PUBLISHED_MARKER}\n", encoding="utf-8")
    print(f"[daily_ops] published daily digest: {issue_url}")

    if push_git:
        rel = str(digest_path.relative_to(ROOT_DIR))
        for cmd in (
            ["git", "add", rel],
            ["git", "commit", "-m", f"chore: add daily digest {date_str}"],
            ["git", "push", "origin", "main"],
        ):
            proc = subprocess.run(cmd, cwd=ROOT_DIR, capture_output=True, text=True)
            if proc.returncode != 0 and "nothing to commit" not in (proc.stdout + proc.stderr).lower():
                print(f"[daily_ops] git warning ({' '.join(cmd)}): {proc.stderr.strip()}")
    return digest_path


def update_github_issue(issue_number: int, body_file: Path, new_title: str = "") -> None:
    gh_bin = shutil.which("gh") or "/Users/machengqiang/.local/bin/gh"
    cmd = [gh_bin, "issue", "edit", str(issue_number), "--body-file", str(body_file)]
    if new_title.strip():
        cmd.extend(["--title", new_title.strip()])
    proc = subprocess.run(cmd, cwd=ROOT_DIR, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"gh issue edit failed: {proc.stderr.strip()}")
    print(f"[daily_ops] updated GitHub Issue #{issue_number}")


def update_sprint_mode(
    date_str: str,
    *,
    force_mode: str = "",
    winner_title: str = "",
    reason: str = "",
    push_git: bool = False,
    now_hour_bjt: int | None = None,
    metrics_dir: Path = METRICS_DIR,
    sprint_path: Path = SPRINT_STATUS_PATH,
    log_dir: Path = ITERATION_LOG_DIR,
    strategy_bucket: str = "",
) -> dict[str, Any]:
    now_bjt = datetime.now(BJT)
    hour_bjt = now_bjt.hour if now_hour_bjt is None else now_hour_bjt
    prev = load_sprint_status(date_str, path=sprint_path)
    summary = summarize_day_metrics(date_str, metrics_dir=metrics_dir)
    snapshot = {
        "checked_hour_bjt": hour_bjt,
        "total_rows": summary["total_rows"],
        "published_count": summary["published_count"],
        "measured_count": summary["measured_count"],
        "max_reads": summary["max_reads"],
        "max_impressions": summary["max_impressions"],
        "max_comments": summary["max_comments"],
    }

    complete = summary["complete_count"]
    ready = complete > 0 and complete == summary["published_count"]
    snapshot["complete_count"] = complete
    snapshot["coverage"] = "complete" if ready else ("partial" if summary["measured_count"] else "missing")
    if not summary["measured_count"]:
        snapshot.update(max_reads=None, max_impressions=None, max_comments=None)

    prev_bucket = str(prev.get("strategy_bucket") or "")
    chosen_bucket = (
        get_strategy_bucket(strategy_bucket)
        if strategy_bucket
        else pick_next_strategy_bucket(prev_bucket, hour_bjt)
    )

    if force_mode == "sprint":
        status = {
            "date": date_str,
            "mode": "sprint",
            "sprint_active": True,
            "manual_sprint": True,
            "winner_title": "",
            "winner_issue": "",
            "rising_title": str((summary.get("rising_hit") or {}).get("title") or "").strip(),
            "rising_issue": str((summary.get("rising_hit") or {}).get("issue_number") or "").strip(),
            "strategy_bucket": chosen_bucket["id"],
            "strategy_name": chosen_bucket["name"],
            "strategy_guidance": chosen_bucket["guidance"],
            "hourly_snapshot": snapshot,
            "reason": reason or f"{hour_bjt:02d}:00 实时联动：今日尚无爆款，提前启动高爆发冲刺加速模式（本轮切入：{chosen_bucket['name']}）",
            "updated_at": now_bjt.isoformat(timespec="seconds"),
        }
    elif force_mode == "followup":
        status = {
            "date": date_str,
            "mode": "followup",
            "sprint_active": True,
            "manual_sprint": False,
            "winner_title": winner_title.strip(),
            "winner_issue": "",
            "rising_title": "",
            "rising_issue": "",
            "strategy_bucket": "followup",
            "strategy_name": "爆款一鱼三吃追打",
            "strategy_guidance": f"围绕已起量爆款《{winner_title.strip()}》追打幕后微头条、换切角长文与评论翻牌续集。",
            "hourly_snapshot": snapshot,
            "reason": reason or f"{hour_bjt:02d}:00 实时联动发现爆款《{winner_title.strip()}》，启动一鱼三吃追打模式",
            "updated_at": now_bjt.isoformat(timespec="seconds"),
        }
    else:
        hit = summary.get("viral_hit")
        rising = summary.get("rising_hit")
        if hit:
            status = {
                "date": date_str,
                "mode": "followup",
                "sprint_active": True,
                "manual_sprint": False,
                "winner_title": str(hit.get("title") or "").strip(),
                "winner_issue": str(hit.get("issue_number") or "").strip(),
                "rising_title": "",
                "rising_issue": "",
                "strategy_bucket": "followup",
                "strategy_name": "爆款一鱼三吃追打",
                "strategy_guidance": f"围绕命中爆款《{str(hit.get('title') or '').strip()}》追打不同切角与翻牌续集。",
                "hourly_snapshot": snapshot,
                "reason": (
                    f"{hour_bjt:02d}:00 每小时巡检命中爆款 #{hit.get('issue_number', '')}《{hit.get('title', '')}》"
                    f"（阅读={hit.get('reads') or '-'} / 展现={hit.get('impressions') or '-'} / 评论={hit.get('comments') or '-'}），自动转入一鱼三吃追打"
                ),
                "updated_at": now_bjt.isoformat(timespec="seconds"),
            }
        elif prev.get("manual_sprint") or (ready and hour_bjt >= 16):
            status = {
                "date": date_str,
                "mode": "sprint",
                "sprint_active": True,
                "manual_sprint": bool(prev.get("manual_sprint")),
                "winner_title": "",
                "winner_issue": "",
                "rising_title": str((rising or {}).get("title") or "").strip(),
                "rising_issue": str((rising or {}).get("issue_number") or "").strip(),
                "strategy_bucket": chosen_bucket["id"],
                "strategy_name": chosen_bucket["name"],
                "strategy_guidance": chosen_bucket["guidance"],
                "hourly_snapshot": snapshot,
                "reason": (
                    f"{hour_bjt:02d}:00 每小时巡检仍未命中爆款（最高阅读={snapshot['max_reads']} / 展现={snapshot['max_impressions']} / 评论={snapshot['max_comments']}），"
                    f"自动轮转至「{chosen_bucket['name']}」冲刺加量（目标 52 篇，硬上限 60 篇）"
                ),
                "updated_at": now_bjt.isoformat(timespec="seconds"),
            }
        elif rising:
            status = {
                "date": date_str,
                "mode": "rising",
                "sprint_active": False,
                "manual_sprint": False,
                "winner_title": "",
                "winner_issue": "",
                "rising_title": str(rising.get("title") or "").strip(),
                "rising_issue": str(rising.get("issue_number") or "").strip(),
                "strategy_bucket": chosen_bucket["id"],
                "strategy_name": chosen_bucket["name"],
                "strategy_guidance": chosen_bucket["guidance"],
                "hourly_snapshot": snapshot,
                "reason": (
                    f"{hour_bjt:02d}:00 每小时巡检发现上升苗头 #{rising.get('issue_number', '')}《{rising.get('title', '')}》"
                    f"（阅读={rising.get('reads') or '-'} / 展现={rising.get('impressions') or '-'}），下小时配合「{chosen_bucket['name']}」试水"
                ),
                "updated_at": now_bjt.isoformat(timespec="seconds"),
            }
        else:
            status = {
                "date": date_str,
                "mode": "watch",
                "sprint_active": False,
                "manual_sprint": False,
                "winner_title": "",
                "winner_issue": "",
                "rising_title": "",
                "rising_issue": "",
                "strategy_bucket": chosen_bucket["id"],
                "strategy_name": chosen_bucket["name"],
                "strategy_guidance": chosen_bucket["guidance"],
                "hourly_snapshot": snapshot,
                "reason": (
                    f"{hour_bjt:02d}:00 每小时巡检完成（已回填 {snapshot['measured_count']} 篇，最高阅读={snapshot['max_reads']}），"
                    f"无爆款→下小时自动轮转「{chosen_bucket['name']}」，16:00 仍无爆款自动开启冲刺"
                ),
                "updated_at": now_bjt.isoformat(timespec="seconds"),
            }

    if status.get("manual_sprint"):
        status["manual_override"] = True
        status["trigger_source"] = "manual"
        status["reason"] = f"手动冲刺，完整回填 {complete}/{summary['published_count']}，不据此判断当日表现。" + reason
    elif status["mode"] == "followup":
        status["manual_override"] = bool(force_mode == "followup")
        status["trigger_source"] = "manual" if force_mode == "followup" else "auto_followup"
    elif status["mode"] == "sprint":
        status["manual_override"] = False
        status["trigger_source"] = "auto_metrics_16h"
    elif not ready and status["mode"] == "watch":
        status["manual_override"] = False
        status["trigger_source"] = "auto_blocked_missing_or_partial_metrics"
        status["reason"] = f"发布或回填待确认，完整回填 {complete}/{summary['published_count']}，暂不自动冲刺。"
    else:
        status["manual_override"] = False
        status["trigger_source"] = f"auto_{status['mode']}"
    path = save_sprint_status(status, path=sprint_path)
    log_path = append_iteration_log(
        {
            "date": date_str,
            "hour_bjt": hour_bjt,
            "event_type": f"manual_{force_mode}" if force_mode else "hourly_sync",
            "trigger_source": status["trigger_source"],
            "manual_override": status["manual_override"],
            "mode": status["mode"],
            "sprint_active": status["sprint_active"],
            "prev_strategy_bucket": prev_bucket,
            "strategy_bucket": status["strategy_bucket"],
            "strategy_name": status["strategy_name"],
            "decision": status["reason"],
            "metrics_snapshot": snapshot,
        },
        log_dir=log_dir,
    )
    print(f"[daily_ops] sprint status -> {status['mode']} ({status['reason']})")
    if push_git:
        rel_files = [str(path.relative_to(ROOT_DIR)), str(log_path.relative_to(ROOT_DIR))]
        for cmd in (
            ["git", "add", *rel_files],
            ["git", "commit", "-m", f"chore: hourly viral sync ({status['mode']}/{status['strategy_bucket']}) for {date_str}"],
            ["git", "pull", "--rebase", "origin", "main"],
            ["git", "push", "origin", "main"],
        ):
            proc = subprocess.run(cmd, cwd=ROOT_DIR, capture_output=True, text=True)
            if proc.returncode != 0 and "nothing to commit" not in (proc.stdout + proc.stderr).lower():
                print(f"[daily_ops] git warning ({' '.join(cmd)}): {proc.stderr.strip()}")
    return status


def build_weekly_review_markdown(
    end_date_str: str,
    *,
    days: int = 7,
    metrics_dir: Path = METRICS_DIR,
    log_dir: Path = ITERATION_LOG_DIR,
) -> str:
    """Aggregate last `days` of Muse metrics + iteration audit logs into a weekly deep-review report."""
    import csv

    end_dt = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    start_dt = end_dt - timedelta(days=days - 1)
    valid_dates = {(start_dt + timedelta(days=i)).isoformat() for i in range(days)}
    months = sorted({d[:7] for d in valid_dates})

    rows: list[dict[str, str]] = []
    for p in sorted(metrics_dir.glob("????-??.csv")):
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                pub = (row.get("published_at") or "").strip()
                eff_day = _bjt_stamp(pub)[:10] if pub else (row.get("date") or "").strip()
                if eff_day in valid_dates:
                    rows.append(row)

    def _num_opt(v: str) -> int | None:
        return _parse_int_metric(v)

    def _num(v: str) -> int:
        parsed = _num_opt(v)
        return parsed if parsed is not None else 0

    def _is_measured(r: dict[str, str]) -> bool:
        return any(_num_opt(r.get(k, "")) is not None for k in ("reads", "impressions", "comments"))

    measured = [r for r in rows if _is_measured(r)]
    unmeasured = [r for r in rows if not _is_measured(r)]
    zero_reads_measured = [r for r in measured if _num_opt(r.get("reads", "")) == 0]
    virals = [
        r
        for r in measured
        if _num(r.get("reads", "")) >= VIRAL_MIN_READS
        or _num(r.get("impressions", "")) >= VIRAL_MIN_IMPRESSIONS
        or _num(r.get("comments", "")) >= VIRAL_MIN_COMMENTS
    ]

    # Breakdown by strategy_bucket
    bucket_names = {b["id"]: b["name"] for b in STRATEGY_BUCKETS}
    bucket_stats: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        b = (r.get("strategy_bucket") or "").strip() or "untagged"
        bucket_stats.setdefault(b, []).append(r)

    bucket_lines: list[str] = []
    for bid, items in sorted(bucket_stats.items(), key=lambda kv: len(kv[1]), reverse=True):
        m_items = [x for x in items if _is_measured(x)]
        avg_reads = int(sum(_num(x.get("reads", "")) for x in m_items) / len(m_items)) if m_items else 0
        max_reads = max((_num(x.get("reads", "")) for x in m_items), default=0)
        v_cnt = sum(
            1
            for x in m_items
            if _num(x.get("reads", "")) >= VIRAL_MIN_READS
            or _num(x.get("impressions", "")) >= VIRAL_MIN_IMPRESSIONS
            or _num(x.get("comments", "")) >= VIRAL_MIN_COMMENTS
        )
        label = bucket_names.get(bid, bid)
        bucket_lines.append(
            f"| {label} | {len(items)} | {len(m_items)} | {avg_reads} | {max_reads} | {v_cnt} |"
        )

    # Breakdown by model attribution (Antigravity vs DeepSeek vs Doubao)
    model_stats: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        ml = infer_model_label(str(r.get("author") or ""))
        model_stats.setdefault(ml, []).append(r)

    model_lines: list[str] = []
    for ml, items in sorted(model_stats.items(), key=lambda kv: len(kv[1]), reverse=True):
        m_items = [x for x in items if _is_measured(x)]
        avg_reads = int(sum(_num(x.get("reads", "")) for x in m_items) / len(m_items)) if m_items else 0
        max_reads = max((_num(x.get("reads", "")) for x in m_items), default=0)
        avg_comments = round(sum(_num(x.get("comments", "")) for x in m_items) / len(m_items), 1) if m_items else 0.0
        v_cnt = sum(
            1
            for x in m_items
            if _num(x.get("reads", "")) >= VIRAL_MIN_READS
            or _num(x.get("impressions", "")) >= VIRAL_MIN_IMPRESSIONS
            or _num(x.get("comments", "")) >= VIRAL_MIN_COMMENTS
        )
        model_lines.append(
            f"| {ml} | {len(items)} | {len(m_items)} | {avg_reads} | {max_reads} | {avg_comments} | {v_cnt} |"
        )

    ranked = sorted(measured, key=lambda x: (_num(x.get("reads", "")) * 5 + _num(x.get("impressions", "")) + _num(x.get("comments", "")) * 200), reverse=True)
    top_lines = [
        f"- `#{r.get('issue_number', '')}`｜{(_bjt_stamp((r.get('published_at') or '').strip())[:10] or r.get('date', ''))}｜`{r.get('strategy_bucket') or r.get('track')}`｜阅读 `{_num(r.get('reads', ''))}` / 展现 `{_num(r.get('impressions', ''))}` / 评论 `{_num(r.get('comments', ''))}`｜**{r.get('title', '')}**"
        for r in ranked[:5]
    ] or ["- （本周尚无已回填成绩数据）"]

    bottom_lines = [
        f"- `#{r.get('issue_number', '')}`｜{(_bjt_stamp((r.get('published_at') or '').strip())[:10] or r.get('date', ''))}｜`{r.get('strategy_bucket') or r.get('track')}`｜阅读 `{_num(r.get('reads', ''))}` / 展现 `{_num(r.get('impressions', ''))}` / 评论 `{_num(r.get('comments', ''))}`｜**{r.get('title', '')}**"
        for r in list(reversed(ranked[-5:]))
    ] if len(ranked) > 1 else ["- （样本不足）"]

    # Audit log entries
    log_entries: list[dict[str, Any]] = []
    for ym in months:
        lp = log_dir / f"{ym}.jsonl"
        if lp.exists():
            for line in lp.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if str(obj.get("date", "")) in valid_dates:
                    log_entries.append(obj)

    log_lines = [
        f"- `{e.get('timestamp_bjt', '')}`｜`{e.get('event_type', '')}`｜`{e.get('mode', '')}`｜`{e.get('strategy_bucket', '')}`：{e.get('decision', '')}"
        for e in log_entries[-30:]
    ] or ["- （本周暂无留痕事件）"]

    return (
        f"# 周度深度复盘报告（{start_dt.isoformat()} 至 {end_dt.isoformat()}）\n\n"
        f"- **总产出**：`{len(rows)}` 篇｜**实测已回填**：`{len(measured)}` 篇（其中实测 0 读 `{len(zero_reads_measured)}` 篇）｜**缺数未回填**：`{len(unmeasured)}` 篇｜**命中爆款**：`{len(virals)}` 篇｜**留痕决策记录**：`{len(log_entries)}` 条\n\n"
        f"## 一、四类策略池实测表现对比（新鲜热点 vs 余温热点 vs 常青痛点 vs 昔日大牛股）\n\n"
        f"| 策略池 | 总篇数 | 有数据篇数 | 均阅读 | 最高阅读 | 爆款数 |\n"
        f"|---|---:|---:|---:|---:|---:|\n"
        + ("\n".join(bucket_lines) if bucket_lines else "| （暂无数据） | 0 | 0 | 0 | 0 | 0 |")
        + "\n\n## 二、三模型赛马战绩对比（Antigravity vs DeepSeek vs 豆包）\n\n"
        + "| 模型通道 | 总篇数 | 有数据篇数 | 均阅读 | 最高阅读 | 均评论 | 爆款数 |\n"
        + "|---|---:|---:|---:|---:|---:|---:|\n"
        + ("\n".join(model_lines) if model_lines else "| （暂无数据） | 0 | 0 | 0 | 0 | 0 | 0 |")
        + "\n\n## 三、本周 Top 5 优等生（做加法标杆）\n\n"
        + "\n".join(top_lines)
        + "\n\n## 四、本周 Bottom 5 待诊断样本（查手艺 vs 减法候选）\n\n"
        + "\n".join(bottom_lines)
        + "\n\n## 五、本周策略换招与加量执行留痕（最近 30 条）\n\n"
        + "\n".join(log_lines)
        + "\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily ops for Toutiao hub-and-spoke workflow")
    parser.add_argument("--label-self", choices=["long", "flash"], help="Rename current pipeline conversation with BJT date")
    parser.add_argument("--archive-self-if-night", action="store_true", help="Archive current conversation if BJT hour >= --night-hour")
    parser.add_argument("--night-hour", type=int, default=22, help="BJT hour threshold for nightly rotation (default 22)")
    parser.add_argument("--night-minute", type=int, default=0, help="BJT minute threshold for nightly rotation (default 0)")
    parser.add_argument("--publish-digest", action="store_true", help="Publish daily digest GitHub Issue")
    parser.add_argument("--publish-digest-if-night", action="store_true", help="Publish daily digest only when BJT hour >= --night-hour (once/day)")
    parser.add_argument("--date", default="", help="Override date YYYY-MM-DD (default today BJT)")
    parser.add_argument("--push", action="store_true", help="Git commit & push daily digest")
    parser.add_argument("--update-issue", type=int, default=0, help="Edit an existing GitHub Issue number")
    parser.add_argument("--body-file", default="", help="Markdown file path for --update-issue")
    parser.add_argument("--title", default="", help="Optional new issue title for --update-issue")
    parser.add_argument("--check-viral-sprint", action="store_true", help="16:00 BJT check metrics CSV and trigger sprint/followup")
    parser.add_argument("--trigger-sprint", action="store_true", help="Manually/Muse activate today's 16:00 viral sprint acceleration")
    parser.add_argument("--trigger-followup", default="", help="Activate one-fish-three-meals followup mode for a winning title")
    parser.add_argument("--reason", default="", help="Optional note for sprint/followup activation")
    parser.add_argument("--strategy-bucket", default="", help="Optional explicit strategy bucket (fresh_hot/lingering_hot/evergreen_pain/fallen_bluechip)")
    parser.add_argument("--weekly-report", action="store_true", help="Generate 7-day deep review report into data/iteration_log/")
    args = parser.parse_args()

    now_bjt = datetime.now(BJT)
    date_str = args.date.strip() or now_bjt.strftime("%Y-%m-%d")
    conv_id = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()

    if args.label_self:
        title = (
            f"📝 头条长文流水线｜{date_str}"
            if args.label_self == "long"
            else f"⚡ 头条微头条流水线｜{date_str}"
        )
        ok = _update_conversation_annotations(conv_id, {"title": title})
        print(f"[daily_ops] label-self ({title}): {'ok' if ok else 'skipped'}")

    is_night_time = (now_bjt.hour > args.night_hour) or (
        now_bjt.hour == args.night_hour and now_bjt.minute >= args.night_minute
    )

    if args.publish_digest or (args.publish_digest_if_night and is_night_time):
        publish_daily_digest(date_str, push_git=args.push, skip_if_exists=args.publish_digest_if_night)

    if args.update_issue:
        if not args.body_file:
            raise SystemExit("--body-file is required with --update-issue")
        update_github_issue(args.update_issue, Path(args.body_file), new_title=args.title)

    if args.trigger_sprint:
        update_sprint_mode(date_str, force_mode="sprint", reason=args.reason, push_git=args.push, strategy_bucket=args.strategy_bucket)
    elif args.trigger_followup:
        update_sprint_mode(date_str, force_mode="followup", winner_title=args.trigger_followup, reason=args.reason, push_git=args.push)
    elif args.check_viral_sprint:
        update_sprint_mode(date_str, reason=args.reason, push_git=args.push, strategy_bucket=args.strategy_bucket)

    if args.weekly_report:
        report_md = build_weekly_review_markdown(date_str, days=7)
        ITERATION_LOG_DIR.mkdir(parents=True, exist_ok=True)
        out = ITERATION_LOG_DIR / f"WEEKLY_REVIEW_{date_str}.md"
        out.write_text(report_md, encoding="utf-8")
        print(f"[daily_ops] wrote weekly deep review report: {out}")

    if args.archive_self_if_night and is_night_time:
        ok = _update_conversation_annotations(conv_id, {"archived": True})
        print(f"[daily_ops] nightly archive-self (BJT {now_bjt.strftime('%H:%M')}): {'ok' if ok else 'skipped'}")


if __name__ == "__main__":
    main()
