from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import LEDGER_PATH, OUTPUT_DIR, PROMPTS_DIR, load_config
from .dedup import (
    compute_slot_id,
    filter_fresh_news,
    is_slot_done,
    load_ledger,
    recent_entries,
    record_entry,
    save_ledger,
)
from .email_sender import build_email_message, render_article_email, send_gmail
from .llm_client import generate_structured_json
from .news_fetcher import NewsItem, enrich_top_candidates, fetch_news

BJT = timezone(timedelta(hours=8))


def infer_long_track(now_bjt: datetime) -> str:
    # 08:00 / 14:00 / 21:00 -> ai (3 articles/day)
    # 11:00 / 18:00         -> hot (2 articles/day: business / auto / world)
    hour = now_bjt.hour
    if hour in (10, 11, 12, 17, 18, 19):
        return "hot"
    return "ai"


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "-", text).strip("-")
    return (cleaned[:32] or "post").strip("-")


def format_news_context(items: list[NewsItem], max_items: int = 16) -> str:
    lines: list[str] = []
    for idx, item in enumerate(items[:max_items], 1):
        block = [
            f"{idx}. [{item.source}] {item.title}",
            f"   时间: {item.published or '最新'}",
            f"   摘要: {item.summary or '无'}",
            f"   链接: {item.url}",
        ]
        if item.full_text:
            block.append(f"   原文摘录:\n   {item.full_text}")
        if item.related_headlines:
            related_str = "\n   - ".join(item.related_headlines)
            block.append(f"   同话题交叉报道:\n   - {related_str}")
        lines.append("\n".join(block))
    return "\n\n".join(lines)


def run(mode: str, track_arg: str, dry_run: bool, skip_if_slot_done: bool) -> Path | None:
    cfg = load_config()
    now_bjt = datetime.now(BJT)
    date_str = now_bjt.strftime("%Y-%m-%d")
    time_str = now_bjt.strftime("%H%M")
    slot_id = compute_slot_id(mode, now_bjt)

    track = "ai" if mode == "flash" else (infer_long_track(now_bjt) if track_arg == "auto" else track_arg)
    print(f"[main] BJT={now_bjt.isoformat(timespec='seconds')} mode={mode} track={track} slot={slot_id} dry_run={dry_run}")

    ledger = load_ledger(LEDGER_PATH)
    if skip_if_slot_done:
        existing = is_slot_done(ledger, slot_id)
        if existing:
            print(
                f"[main] Slot '{slot_id}' already completed by {existing.get('author', 'unknown')} "
                f"({existing.get('title', '')}). Skipping cloud fallback."
            )
            return None

    raw_items = fetch_news(track=track, tavily_api_key=cfg.tavily_api_key)
    if not raw_items:
        raise RuntimeError(f"Failed to fetch any news items for track={track}")

    lookback_days = 2 if mode == "flash" else 7
    fresh_items = filter_fresh_news(raw_items, ledger, lookback_days=lookback_days)
    candidates = fresh_items if fresh_items else raw_items[:10]

    # Deep full-article & cross-source enrichment for long articles
    if mode == "long":
        print("[main] enriching top candidates with full article text + cross-source coverage...")
        candidates = enrich_top_candidates(candidates, top_n=5)

    print(f"[main] fetched={len(raw_items)}, fresh={len(fresh_items)}, using={len(candidates)}")

    recent_titles = [e.get("topic") or e.get("title", "") for e in recent_entries(ledger, days=lookback_days)[-15:]]
    avoid_block = "\n".join(f"- {t}" for t in recent_titles if t) or "（暂无）"

    prompt_file = PROMPTS_DIR / ("ai_flash_system.md" if mode == "flash" else "long_article_system.md")
    system_prompt = prompt_file.read_text(encoding="utf-8")

    track_desc = (
        "AI与科技前沿（大模型、算力芯片、AI应用、科技巨头动态）"
        if track == "ai"
        else "商业、新能源汽车、产业洗牌或国际重大财经科技热点"
    )
    user_prompt = (
        f"当前北京时间：{now_bjt.strftime('%Y年%m月%d日 %H:%M')}\n"
        f"本次赛道：{track_desc}\n\n"
        f"以下近期已写过的选题严禁重复：\n{avoid_block}\n\n"
        f"以下是刚刚抓取的最新真实资讯候选（前几条已附原文摘录和同话题交叉报道），请优先挑选素材最扎实的一条深挖，严格基于素材事实写作，严禁编造素材里没有的数字：\n\n"
        f"{format_news_context(candidates)}"
    )

    result, provider_label = generate_structured_json(
        cfg.primary_llm,
        cfg.fallback_llm,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.72,
        max_tokens=4096 if mode == "long" else 1400,
    )

    topic = str(result.get("selected_topic_title") or "").strip()
    source_urls = [str(u).strip() for u in (result.get("source_urls") or []) if str(u).strip()]

    if mode == "long":
        title = str(result.get("main_title") or topic or "今日热点深度观察").strip()
        alt_titles = [str(t).strip() for t in (result.get("alt_titles") or []) if str(t).strip()]
        body_md = str(result.get("body_markdown") or "").strip()
        badge = "头条长文 · AI科技（云端DeepSeek兜底）" if track == "ai" else "头条长文 · 商业热点（云端DeepSeek兜底）"
        subject = f"[头条长文·{'AI科技' if track == 'ai' else '商业热点'}] {title}"
        subdir = OUTPUT_DIR / date_str / "articles"
    else:
        title = str(result.get("headline") or topic or "实时AI快讯").strip()
        alt_titles = []
        body_md = str(result.get("body_text") or "").strip()
        badge = "AI微头条快讯（云端DeepSeek兜底）"
        subject = f"[AI微头条快讯] {title}"
        subdir = OUTPUT_DIR / date_str / "flash"

    if not body_md:
        raise RuntimeError(f"LLM returned empty body: {result}")

    plain_text, html_body = render_article_email(
        badge=badge,
        title=title,
        alt_titles=alt_titles,
        body_markdown=body_md,
        source_urls=source_urls,
        provider_label=f"cloud/{provider_label}",
    )

    subdir.mkdir(parents=True, exist_ok=True)
    out_file = subdir / f"{time_str}-{slugify(title)}.md"
    out_file.write_text(plain_text, encoding="utf-8")
    print(f"[main] saved draft to {out_file}")

    emailed = False
    if dry_run:
        print("[main] --dry-run enabled: skipping Gmail send & ledger update.")
    else:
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
        print(f"[main] sent email to {cfg.email.to_addr}: {subject}")

        record_entry(
            ledger,
            slot_id=slot_id,
            author="cloud-deepseek",
            mode=mode,
            track=track,
            topic=topic or title,
            title=title,
            source_urls=source_urls,
            output_file=str(out_file.relative_to(OUTPUT_DIR.parent)),
            emailed=emailed,
        )
        save_ledger(LEDGER_PATH, ledger)
        print(f"[main] updated ledger ({len(ledger['entries'])} entries)")

    return out_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Toutiao Cloud Content Agent (ModelScope DeepSeek -> Gmail)")
    parser.add_argument("--mode", choices=["long", "flash"], required=True, help="long=长文, flash=AI实时微头条")
    parser.add_argument("--track", choices=["auto", "ai", "hot"], default="auto", help="长文赛道")
    parser.add_argument("--dry-run", action="store_true", help="仅生成并保存到本地，不发邮件不写台账")
    parser.add_argument(
        "--skip-if-slot-done",
        action="store_true",
        help="若当前时间槽位已由本机 Antigravity 完成，则自动跳过",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run(
        mode=args.mode,
        track_arg=args.track,
        dry_run=args.dry_run,
        skip_if_slot_done=args.skip_if_slot_done,
    )
