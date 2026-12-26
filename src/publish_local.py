"""Local Antigravity handoff CLI: save draft into posts/, publish a GitHub Issue, claim slot in ledger, and git push."""

from __future__ import annotations

import argparse
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import LEDGER_PATH, POSTS_DIR, ROOT_DIR, load_config
from .dedup import (
    DAILY_HARD_CAP,
    append_archive_entry,
    compute_slot_id,
    count_day_entries,
    effective_daily_targets,
    load_ledger,
    load_sprint_status,
    post_day_dir,
    record_entry,
    save_ledger,
    sync_metrics_row,
)
from .github_publisher import create_github_issue, format_post_markdown, infer_model_label, sanitize_flash_body
from .main import infer_flash_track, infer_long_track, slugify
from .quality_gate import check_draft_quality

BJT = timezone(timedelta(hours=8))


def _sync_to_github(slot_id: str, post_rel_path: str) -> None:
    cmds = [
        ["git", "add", "data/ledger.json", "data/archive", "data/metrics/" + slot_id[:7] + ".csv", post_rel_path],
        ["git", "commit", "-m", f"chore: publish {slot_id} by local Antigravity"],
        ["git", "pull", "--rebase", "origin", "main"],
        ["git", "push", "origin", "main"],
    ]
    for cmd in cmds:
        proc = subprocess.run(cmd, cwd=ROOT_DIR, capture_output=True, text=True)
        if proc.returncode != 0:
            if "nothing to commit" in (proc.stdout + proc.stderr).lower():
                continue
            print(f"[publish_local] git step warning ({' '.join(cmd)}): {proc.stderr.strip()}")
            raise RuntimeError(f"git {cmd[1]} failed: {proc.stderr.strip()}")


def publish_local(
    *,
    mode: str,
    track: str,
    title: str,
    topic: str,
    body_file: Path,
    alt_titles: list[str],
    source_urls: list[str],
    push_git: bool,
    dry_run: bool,
    respect_daily_target: bool = False,
    ignore_daily_cap: bool = False,
    strategy_bucket: str = "",
    model_tag: str = "antigravity",
    desk_slot: str = "",
    direction: str = "",
    angle: str = "",
    structure_type: str = "",
    planned_direction: str = "",
    actual_direction: str = "",
    planned_pool: str = "",
    actual_pool: str = "",
    value_score: int = 0,
    heat_level: str = "",
) -> Path | None:
    cfg = load_config()
    now_bjt = datetime.now(BJT)
    date_str = now_bjt.strftime("%Y-%m-%d")
    time_str = now_bjt.strftime("%H%M")
    slot_id = compute_slot_id(mode, now_bjt)
    if track == "auto":
        resolved_track = infer_flash_track(now_bjt) if mode == "flash" else infer_long_track(now_bjt)
    else:
        resolved_track = track

    if not dry_run:
        if not desk_slot or not desk_slot.startswith(f"{date_str}:{mode}:desk") or date_str < "2026-12-27":
            print("[publish_local] Old schedules disabled. Use the curated desk queue.")
            return None
        slot_id = desk_slot
        if push_git:
            subprocess.run(["git", "pull", "--ff-only", "origin", "main"], cwd=ROOT_DIR, check=True, capture_output=True)
        ledger = load_ledger(LEDGER_PATH)
        total_today, long_today, flash_today = count_day_entries(ledger, date_str)
        total_target, long_target, flash_target = effective_daily_targets(date_str)
        if any(e.get("slot_id") == slot_id for e in ledger["entries"]):
            return None
        if total_today >= DAILY_HARD_CAP:
            raise RuntimeError(
                f"Daily hard cap reached ({total_today}/{DAILY_HARD_CAP} on {date_str}); "
                "refusing to publish more posts today to avoid content flooding."
            )
        mode_cap = long_target if mode == "long" else flash_target
        mode_count = long_today if mode == "long" else flash_today
        if total_today >= total_target or mode_count >= mode_cap:
            print(f"[publish_local] Daily quota reached for {mode}.")
            return None

    tag_low = (model_tag or "antigravity").strip().lower()
    if tag_low in ("doubao", "豆包"):
        author_id = "local/doubao-2.1-pro"
        provider_display = "local/Doubao-2.1-Pro"
        source_display = "豆包亲写"
    elif tag_low == "deepseek":
        author_id = "local/deepseek"
        provider_display = "local/DeepSeek"
        source_display = "DeepSeek"
    else:
        author_id = "local-antigravity"
        provider_display = "local/Antigravity"
        source_display = "Antigravity 本机"
    model_label = infer_model_label(author_id)

    body_md = body_file.read_text(encoding="utf-8").strip()
    if mode == "flash":
        body_md = sanitize_flash_body(body_md)
    gate_issues = check_draft_quality(mode=mode, track=resolved_track, title=title, body=body_md)
    if gate_issues and not dry_run:
        raise RuntimeError(
            "Pre-publish quality gate blocked watery/non-compliant draft: " + "; ".join(gate_issues)
        )
    if mode == "long":
        track_label = "AI科技" if resolved_track == "ai" else ("股市复盘" if resolved_track == "stock" else "财经民生")
        badge = f"头条长文 · {track_label}（{source_display} · {model_label}）"
        issue_title = f"[头条长文·{track_label}] {title}"
        labels = ["头条长文", track_label, "本机Antigravity", model_label]
        subdir = post_day_dir(POSTS_DIR, date_str) / "articles"
    else:
        if resolved_track == "ai":
            badge = f"科技微头条（{source_display} · {model_label}）"
            issue_title = f"[科技微头条] {title}"
            labels = ["热点微头条", "AI科技", "本机Antigravity", model_label]
        elif resolved_track == "stock":
            badge = f"股市微头条（{source_display} · {model_label}）"
            issue_title = f"[股市微头条] {title}"
            labels = ["热点微头条", "股市复盘", "本机Antigravity", model_label]
        else:
            badge = f"热点微头条（{source_display} · {model_label}）"
            issue_title = f"[热点微头条] {title}"
            labels = ["热点微头条", "财经民生", "本机Antigravity", model_label]
        subdir = post_day_dir(POSTS_DIR, date_str) / "flash"

    post_markdown = format_post_markdown(
        badge=badge,
        title=title,
        alt_titles=alt_titles,
        body_markdown=body_md,
        source_urls=source_urls,
        provider_label=provider_display,
        slot_id=slot_id,
    )

    subdir.mkdir(parents=True, exist_ok=True)
    out_file = subdir / f"{time_str}-{slugify(title)}.md"
    out_file.write_text(post_markdown, encoding="utf-8")
    post_rel_path = str(out_file.relative_to(ROOT_DIR))

    if not dry_run:
        issue_url = create_github_issue(
            cfg.github,
            issue_title=issue_title,
            issue_body=post_markdown,
            labels=labels,
            repo_dir=ROOT_DIR,
        )
        print(f"[publish_local] published GitHub Issue: {issue_url}")

        ledger = load_ledger(LEDGER_PATH)
        resolved_bucket = strategy_bucket.strip() or str(
            load_sprint_status(date_str).get("strategy_bucket")
            or ("fallen_bluechip" if resolved_track == "stock" else "fresh_hot")
        )
        record_entry(
            ledger,
            slot_id=slot_id,
            author=author_id,
            mode=mode,
            track=resolved_track,
            topic=topic or title,
            title=title,
            source_urls=source_urls,
            output_file=post_rel_path,
            emailed=False,
            strategy_bucket=resolved_bucket,
        )
        ledger["entries"][-1]["issue_url"] = issue_url
        entry = ledger["entries"][-1]
        entry.update(
            direction=direction,
            planned_direction=planned_direction or direction,
            actual_direction=actual_direction or direction,
            planned_pool=planned_pool,
            actual_pool=actual_pool,
            value_score=value_score,
            heat_level=heat_level,
            angle=angle,
            structure_type=structure_type,
        )
        save_ledger(LEDGER_PATH, ledger)
        append_archive_entry(entry)
        sync_metrics_row(entry)
        print(f"[publish_local] claimed slot {slot_id} in ledger, archive & metrics index")

        if push_git:
            _sync_to_github(slot_id, post_rel_path)
            print(f"[publish_local] synced {post_rel_path} + slot {slot_id} to GitHub")
    else:
        print(f"[publish_local] --dry-run saved preview to {out_file} (slot={slot_id})")

    return out_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish a locally written Antigravity draft to GitHub Issues + repo")
    parser.add_argument("--mode", choices=["long", "flash"], required=True)
    parser.add_argument("--track", choices=["auto", "ai", "hot", "stock"], default="auto")
    parser.add_argument("--title", required=True)
    parser.add_argument("--topic", default="")
    parser.add_argument("--body-file", required=True)
    parser.add_argument("--alt-title", action="append", default=[])
    parser.add_argument("--source-url", action="append", default=[])
    parser.add_argument("--push", action="store_true", help="Commit & push post + ledger.json to GitHub")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--respect-daily-target",
        action="store_true",
        help="Skip cleanly if daily target (40 total / 24 long / 16 flash) is already met",
    )
    parser.add_argument(
        "--ignore-daily-cap",
        action="store_true",
        help="Bypass the 60/day hard cap (emergency manual override only)",
    )
    parser.add_argument(
        "--strategy-bucket",
        default="",
        help="Optional strategy bucket tag (fresh_hot / lingering_hot / evergreen_pain / fallen_bluechip)",
    )
    parser.add_argument(
        "--model-tag",
        choices=["antigravity", "doubao", "deepseek"],
        default="antigravity",
        help="Model attribution tag for cross-model A/B tracking (default: antigravity)",
    )
    args = parser.parse_args()

    publish_local(
        mode=args.mode,
        track=args.track,
        title=args.title,
        topic=args.topic,
        body_file=Path(args.body_file),
        alt_titles=args.alt_title,
        source_urls=args.source_url,
        push_git=args.push,
        dry_run=args.dry_run,
        respect_daily_target=args.respect_daily_target,
        ignore_daily_cap=args.ignore_daily_cap,
        strategy_bucket=args.strategy_bucket,
        model_tag=args.model_tag,
    )


if __name__ == "__main__":
    main()
