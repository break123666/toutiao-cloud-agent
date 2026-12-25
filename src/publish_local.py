"""Local Antigravity handoff CLI: send locally written draft to Gmail, claim slot in ledger, and sync to GitHub."""

from __future__ import annotations

import argparse
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import LEDGER_PATH, OUTPUT_DIR, ROOT_DIR, load_config
from .dedup import compute_slot_id, load_ledger, record_entry, save_ledger
from .email_sender import build_email_message, render_article_email, send_gmail
from .main import infer_long_track, slugify

BJT = timezone(timedelta(hours=8))


def _sync_ledger_to_github(slot_id: str) -> None:
    cmds = [
        ["git", "pull", "--rebase", "origin", "main"],
        ["git", "add", "data/ledger.json"],
        ["git", "commit", "-m", f"chore: claim slot {slot_id} by local Antigravity"],
        ["git", "push", "origin", "main"],
    ]
    for cmd in cmds:
        proc = subprocess.run(cmd, cwd=ROOT_DIR, capture_output=True, text=True)
        if proc.returncode != 0:
            # Ignore "nothing to commit" cleanly
            if "nothing to commit" in (proc.stdout + proc.stderr).lower():
                continue
            print(f"[publish_local] git step warning ({' '.join(cmd)}): {proc.stderr.strip()}")
            if cmd[1] == "push":
                raise RuntimeError(f"git push failed: {proc.stderr.strip()}")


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
) -> Path:
    cfg = load_config()
    now_bjt = datetime.now(BJT)
    date_str = now_bjt.strftime("%Y-%m-%d")
    time_str = now_bjt.strftime("%H%M")
    slot_id = compute_slot_id(mode, now_bjt)
    resolved_track = "ai" if mode == "flash" else (infer_long_track(now_bjt) if track == "auto" else track)

    body_md = body_file.read_text(encoding="utf-8").strip()
    if mode == "long":
        badge = "头条长文 · AI科技（Antigravity 本机优先）" if resolved_track == "ai" else "头条长文 · 商业热点（Antigravity 本机优先）"
        subject = f"[头条长文·{'AI科技' if resolved_track == 'ai' else '商业热点'}] {title}"
        subdir = OUTPUT_DIR / date_str / "articles"
    else:
        badge = "AI微头条快讯（Antigravity 本机优先）"
        subject = f"[AI微头条快讯] {title}"
        subdir = OUTPUT_DIR / date_str / "flash"

    plain_text, html_body = render_article_email(
        badge=badge,
        title=title,
        alt_titles=alt_titles,
        body_markdown=body_md,
        source_urls=source_urls,
        provider_label="local/Antigravity",
    )

    subdir.mkdir(parents=True, exist_ok=True)
    out_file = subdir / f"{time_str}-{slugify(title)}.md"
    out_file.write_text(plain_text, encoding="utf-8")

    emailed = False
    if not dry_run:
        msg = build_email_message(
            cfg.email,
            subject=subject,
            plain_text=plain_text,
            html_body=html_body,
            attachment_filename=out_file.name,
            attachment_content=plain_text,
        )
        send_gmail(cfg.email, msg)
        emailed = True
        print(f"[publish_local] sent Gmail to {cfg.email.to_addr}: {subject}")

        # Pull latest ledger before appending to avoid conflicts with cloud runs
        if push_git:
            subprocess.run(["git", "pull", "--rebase", "origin", "main"], cwd=ROOT_DIR, capture_output=True)

        ledger = load_ledger(LEDGER_PATH)
        record_entry(
            ledger,
            slot_id=slot_id,
            author="local-antigravity",
            mode=mode,
            track=resolved_track,
            topic=topic or title,
            title=title,
            source_urls=source_urls,
            output_file=str(out_file.relative_to(ROOT_DIR)),
            emailed=emailed,
        )
        save_ledger(LEDGER_PATH, ledger)
        print(f"[publish_local] claimed slot {slot_id} in ledger")

        if push_git:
            _sync_ledger_to_github(slot_id)
            print(f"[publish_local] synced slot {slot_id} to GitHub so cloud fallback skips")
    else:
        print(f"[publish_local] --dry-run saved preview to {out_file} (slot={slot_id})")

    return out_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish a locally written Antigravity draft to Gmail & sync slot")
    parser.add_argument("--mode", choices=["long", "flash"], required=True)
    parser.add_argument("--track", choices=["auto", "ai", "hot"], default="auto")
    parser.add_argument("--title", required=True)
    parser.add_argument("--topic", default="")
    parser.add_argument("--body-file", required=True)
    parser.add_argument("--alt-title", action="append", default=[])
    parser.add_argument("--source-url", action="append", default=[])
    parser.add_argument("--push", action="store_true", help="Commit & push ledger.json to GitHub")
    parser.add_argument("--dry-run", action="store_true")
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
    )


if __name__ == "__main__":
    main()
