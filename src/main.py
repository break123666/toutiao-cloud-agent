from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import LEDGER_PATH, PLAYBOOK_PATH, POSTS_DIR, PROMPTS_DIR, ROOT_DIR, load_config
from .dedup import (
    DAILY_HARD_CAP,
    append_archive_entry,
    compute_slot_id,
    count_day_entries,
    effective_daily_targets,
    filter_fresh_news,
    is_slot_done,
    load_ledger,
    load_sprint_status,
    post_day_dir,
    recent_entries,
    record_entry,
    save_ledger,
    sync_metrics_row,
)
from .github_publisher import create_github_issue, format_post_markdown, infer_model_label, sanitize_flash_body
from .llm_client import generate_structured_json
from .news_fetcher import NewsItem, enrich_top_candidates, fetch_news
from .quality_gate import check_draft_quality

BJT = timezone(timedelta(hours=8))


def infer_long_track(now_bjt: datetime) -> str:
    # 每日 24 篇长文（09:00–20:30 每半小时 1 篇，与 16 篇微头条合计 40 篇/天，硬上限 60 篇）：
    # 2026-12-26 真实点击率止血版（万科 9.9% / 智飞 5.42% / 社保 6.07% vs 泛科普 0%）：
    # 8 篇/天  -> stock（09:30, 10:30, 11:30, 13:30, 15:00, 16:30, 18:30, 19:30：大牛股/知名大白马跌落神坛复盘）
    # 2 篇/天  -> ai   （14:00, 20:00：仅限大厂/芯片/饭碗级硬冲突，禁写小众科普）
    # 14 篇/天 -> hot  （其余 14 档：知名大企业危机、社保养老/人口硬账、大额金融真案、政策钱包算账）
    is_half_slot = now_bjt.minute >= 28
    if (now_bjt.hour in (9, 10, 11, 13, 16, 18, 19) and is_half_slot) or (now_bjt.hour == 15 and not is_half_slot):
        return "stock"
    if now_bjt.hour in (14, 20) and not is_half_slot:
        return "ai"
    return "hot"


def infer_flash_track(now_bjt: datetime) -> str:
    # 每日 16 篇热点微头条（07:20–22:20 每小时 1 篇，与 24 篇长文合计 40 篇/天）：
    # 4 篇/天  -> stock（09:20, 11:20, 15:20, 19:20：与 8 篇股市长文合计每日 12 篇高点击率股市专线）
    # 2 篇/天  -> ai   （10:20, 20:20：大众秒懂巨头/芯片科技热点）
    # 10 篇/天 -> hot  （其余 10 档：大企业动态、社保养老人口、金融大案与头条热榜高互动短评）
    if now_bjt.hour in (9, 11, 15, 19):
        return "stock"
    if now_bjt.hour in (10, 20):
        return "ai"
    return "hot"


def load_viral_playbook(path: Path = PLAYBOOK_PATH, max_chars: int = 2600) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()[:max_chars]


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "-", text).strip("-")
    return (cleaned[:32] or "post").strip("-")


def format_news_context(items: list[NewsItem], max_items: int = 24) -> str:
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


def run(
    mode: str,
    track_arg: str,
    dry_run: bool,
    skip_if_slot_done: bool,
    ignore_daily_cap: bool = False,
    sprint_only: bool = False,
) -> Path | None:
    cfg = load_config()
    now_bjt = datetime.now(BJT)
    date_str = now_bjt.strftime("%Y-%m-%d")
    time_str = now_bjt.strftime("%H%M")
    slot_id = compute_slot_id(mode, now_bjt)
    sprint_status = load_sprint_status(date_str)

    if sprint_only and not sprint_status.get("sprint_active"):
        print(f"[main] --sprint-only slot skipped: 16:00 viral sprint is not active on {date_str}.")
        return None
    if sprint_only:
        slot_id = f"{date_str}:{mode}:sprint{time_str}"

    if track_arg == "auto":
        if sprint_only:
            track = "stock" if (now_bjt.hour % 2 == 1) else "hot"
        else:
            track = infer_flash_track(now_bjt) if mode == "flash" else infer_long_track(now_bjt)
    else:
        track = track_arg
    print(f"[main] BJT={now_bjt.isoformat(timespec='seconds')} mode={mode} track={track} slot={slot_id} sprint={sprint_status.get('mode')} dry_run={dry_run}")

    ledger = load_ledger(LEDGER_PATH)
    total_today, long_today, flash_today = count_day_entries(ledger, date_str)
    total_target, long_target, flash_target = effective_daily_targets(date_str)
    if not ignore_daily_cap and total_today >= DAILY_HARD_CAP:
        print(
            f"[main] Daily hard cap reached ({total_today}/{DAILY_HARD_CAP} on {date_str}). "
            f"Stopping to prevent content flooding."
        )
        return None
    if skip_if_slot_done:
        if total_today >= total_target:
            print(
                f"[main] Daily target reached ({total_today}/{total_target} on {date_str}). "
                f"Skipping scheduled cloud run."
            )
            return None
        mode_cap = long_target if mode == "long" else flash_target
        mode_count = long_today if mode == "long" else flash_today
        if mode_count >= mode_cap:
            print(
                f"[main] Daily {mode} quota reached ({mode_count}/{mode_cap} on {date_str}). "
                f"Skipping scheduled cloud run."
            )
            return None
        existing = is_slot_done(ledger, slot_id)
        if existing:
            print(
                f"[main] Slot '{slot_id}' already completed by {existing.get('author', 'unknown')} "
                f"({existing.get('title', '')}). Skipping cloud fallback."
            )
            return None

    raw_items = fetch_news(track=track, tavily_api_key=cfg.tavily_api_key, mode=mode)
    if not raw_items:
        raise RuntimeError(f"Failed to fetch any news items for track={track}")

    lookback_days = 2 if mode == "flash" else 7
    fresh_items = filter_fresh_news(raw_items, ledger, lookback_days=lookback_days)
    candidates = fresh_items if fresh_items else raw_items[:10]

    if mode == "long":
        print("[main] enriching top candidates with full article text + cross-source coverage...")
        candidates = enrich_top_candidates(candidates, top_n=6)

    print(f"[main] fetched={len(raw_items)}, fresh={len(fresh_items)}, using={len(candidates)}")

    recent_titles = [e.get("topic") or e.get("title", "") for e in recent_entries(ledger, days=lookback_days)[-15:]]
    avoid_block = "\n".join(f"- {t}" for t in recent_titles if t) or "（暂无）"

    if mode == "long":
        prompt_file = PROMPTS_DIR / "long_article_system.md"
    else:
        prompt_file = PROMPTS_DIR / ("ai_flash_system.md" if track == "ai" else "hot_flash_system.md")
    system_prompt = prompt_file.read_text(encoding="utf-8")

    if track == "ai":
        track_desc = (
            "泛大众 AI 与科技博弈（只选普通人秒懂、有切身冲突的事件：巨头命运与芯片博弈、冲击就业/隐私/伦理的 AI 事件、"
            "直接影响消费与产业洗牌的硬突破；严禁纯技术参数、底层架构和 ToB 发布会水稿）"
        )
    elif track == "stock":
        track_desc = (
            "A股/港美股明星大牛股跌落神坛复盘与股市强反差热点（核心抓“昔日人人追捧的超级白马股/行业茅，如今市值蒸发、"
            "业绩大变脸、股价腰斩甚至脚踝斩、高杠杆或退市警报”的极值反差财报商业复盘，以及当日盘面强反差热点；"
            "必须用真实峰值市值 vs 现值、财报盈亏与股东户数算硬账，严禁荐股、预测点位或给买卖建议）"
        )
    else:
        track_desc = (
            "高点击率强实体财经民生与大企业危机（必须带人人认识的知名大公司/大制度实体锚点：优先社保养老金/医保/出生人口、"
            "知名大企业停工裁员与债务危机、大额金融/保险/银行真实纠纷、消费税/个税/车船税/房贷利率硬账；"
            "严禁无名泛消费科普避坑稿如羽绒服/龙利鱼/代购/办卡跑路/护工科普，严禁荐股和投资买卖指令）"
        )
    playbook_text = load_viral_playbook()
    playbook_block = (
        f"以下是近期从今日头条真实高互动推荐流提炼的最新爆款学习手册（写作时必须吸收其高互动规律、避开扑街黑名单）：\n{playbook_text}\n\n"
        if playbook_text
        else ""
    )
    sprint_block = ""
    if sprint_status.get("mode") == "followup" and sprint_status.get("winner_title"):
        sprint_block = (
            f"【🚀 每小时实时联动：一鱼三吃追打模式已开启】今日已命中爆款《{sprint_status['winner_title']}》，"
            f"请优先从不同切角、上下游关联群体或延展算账角度做高爆发追打（绝不重复复述原文），乘胜放大流量！\n\n"
        )
    elif sprint_status.get("sprint_active"):
        bucket_hint = ""
        if sprint_status.get("strategy_name"):
            bucket_hint = f"\n本小时轮转测试策略：**{sprint_status['strategy_name']}**——{sprint_status.get('strategy_guidance', '')}"
        sprint_block = (
            "【🔥 每小时实时联动：高爆发冲刺模式已开启】今日截至目前尚无爆款，本篇为必出爆款冲锋稿！"
            "请务必挑选最具强冲突、强数字反差与全民切身痛点的一手素材，"
            f"把标题具体实体词、折叠线/前3句钩子和结尾递话筒做到极致！{bucket_hint}\n\n"
        )
    elif sprint_status.get("mode") == "rising" and sprint_status.get("rising_title"):
        sprint_block = (
            f"【📈 每小时实时联动：发现上升苗头】今日《{sprint_status['rising_title']}》数据正在抬头，"
            f"可顺势关注同人群关心的相邻强痛点或换切角深化，加速冲破爆款线。\n\n"
        )
    elif sprint_status.get("strategy_name"):
        sprint_block = (
            f"【🎯 本小时策略实验方向：{sprint_status['strategy_name']}】{sprint_status.get('strategy_guidance', '')}\n\n"
        )
    user_prompt = (
        f"当前北京时间：{now_bjt.strftime('%Y年%m月%d日 %H:%M')}\n"
        f"本次赛道：{track_desc}\n\n"
        f"{sprint_block}"
        f"{playbook_block}"
        f"以下近期已写过的选题严禁重复：\n{avoid_block}\n\n"
        f"以下是刚刚抓取的最新真实资讯候选（前几条已附原文摘录和同话题交叉报道），请优先挑选与普通人切身利益或强公共冲突最相关、素材最扎实的一条深挖：\n"
        f"- 严格基于素材事实写作，严禁编造数字和虚构人物故事；\n"
        f"- 绝对禁止水内容、凑字数、空洞抒情和固定模板套话；\n"
        f"- 标题控制在 15-25 字（快讯 ≤20 字），尽量不用冒号，不藏主语搞低质标题党。\n\n"
        f"{format_news_context(candidates)}"
    )

    result, provider_label = generate_structured_json(
        cfg.providers,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.72,
        max_tokens=16384 if mode == "long" else 4096,
    )

    def _extract_fields(res: dict) -> tuple[str, list[str], str, str, list[str]]:
        tpc = str(res.get("selected_topic_title") or "").strip()
        urls = [str(u).strip() for u in (res.get("source_urls") or []) if str(u).strip()]
        if mode == "long":
            ttl = str(res.get("main_title") or tpc or "今日热点深度观察").strip()
            alts = [str(t).strip() for t in (res.get("alt_titles") or []) if str(t).strip()]
            bdy = str(res.get("body_markdown") or "").strip()
        else:
            ttl = str(res.get("headline") or tpc or "今日热点微头条").strip()
            alts = []
            bdy = sanitize_flash_body(str(res.get("body_text") or ""))
        return tpc, urls, ttl, bdy, alts

    topic, source_urls, title, body_md, alt_titles = _extract_fields(result)
    if not body_md:
        raise RuntimeError(f"LLM returned empty body: {result}")

    # Pre-publish quality gate: catch AI slop / watery drafts and rewrite once before publishing
    gate_issues = check_draft_quality(mode=mode, track=track, title=title, body=body_md)
    if gate_issues:
        print(f"[quality_gate] initial draft flagged ({len(gate_issues)} issues): {'; '.join(gate_issues)}. Rewriting once...")
        fix_prompt = (
            f"{user_prompt}\n\n"
            f"【⚠️ 重要：你刚才的初稿未通过发前质检门禁，请彻底返工重写】\n"
            f"不合格问题清单：\n"
            + "\n".join(f"- {iss}" for iss in gate_issues)
            + "\n请砍掉所有水分和 AI 腔，用更像真人聊天、有趣好玩、有真实账本与获得感的写法重新输出严格 JSON。"
        )
        result, provider_label = generate_structured_json(
            cfg.providers,
            system_prompt=system_prompt,
            user_prompt=fix_prompt,
            temperature=0.68,
            max_tokens=16384 if mode == "long" else 4096,
        )
        topic, source_urls, title, body_md, alt_titles = _extract_fields(result)
        gate_issues = check_draft_quality(mode=mode, track=track, title=title, body=body_md)
        if gate_issues:
            print(f"[quality_gate] REJECTED after rewrite ({'; '.join(gate_issues)}). Skipping publish to protect account quality.")
            return None
        print("[quality_gate] rewrite passed all checks!")

    if mode == "long":
        track_label = "AI科技" if track == "ai" else ("股市复盘" if track == "stock" else "财经民生")
        model_label = infer_model_label(provider_label)
        badge = f"头条长文 · {track_label}（云端 · {model_label}）"
        issue_title = f"[头条长文·{track_label}] {title}"
        labels = ["头条长文", track_label, "云端自动兜底", model_label]
        subdir = post_day_dir(POSTS_DIR, date_str) / "articles"
    else:
        model_label = infer_model_label(provider_label)
        if track == "ai":
            badge = f"科技微头条（云端 · {model_label}）"
            issue_title = f"[科技微头条] {title}"
            labels = ["热点微头条", "AI科技", "云端自动兜底", model_label]
        elif track == "stock":
            badge = f"股市微头条（云端 · {model_label}）"
            issue_title = f"[股市微头条] {title}"
            labels = ["热点微头条", "股市复盘", "云端自动兜底", model_label]
        else:
            badge = f"热点微头条（云端 · {model_label}）"
            issue_title = f"[热点微头条] {title}"
            labels = ["热点微头条", "财经民生", "云端自动兜底", model_label]
        subdir = post_day_dir(POSTS_DIR, date_str) / "flash"

    post_markdown = format_post_markdown(
        badge=badge,
        title=title,
        alt_titles=alt_titles,
        body_markdown=body_md,
        source_urls=source_urls,
        provider_label=f"cloud/{provider_label}",
        slot_id=slot_id,
    )

    subdir.mkdir(parents=True, exist_ok=True)
    out_file = subdir / f"{time_str}-{slugify(title)}.md"
    out_file.write_text(post_markdown, encoding="utf-8")
    print(f"[main] saved post to {out_file}")

    if dry_run:
        print("[main] --dry-run enabled: skipping GitHub Issue & ledger update.")
    else:
        issue_url = create_github_issue(
            cfg.github,
            issue_title=issue_title,
            issue_body=post_markdown,
            labels=labels,
            repo_dir=ROOT_DIR,
        )
        print(f"[main] published GitHub Issue: {issue_url}")

        record_entry(
            ledger,
            slot_id=slot_id,
            author=f"cloud/{provider_label}",
            mode=mode,
            track=track,
            topic=topic or title,
            title=title,
            source_urls=source_urls,
            output_file=str(out_file.relative_to(ROOT_DIR)),
            emailed=False,
            strategy_bucket=str(sprint_status.get("strategy_bucket") or ("fallen_bluechip" if track == "stock" else "fresh_hot")),
        )
        ledger["entries"][-1]["issue_url"] = issue_url
        entry = ledger["entries"][-1]
        save_ledger(LEDGER_PATH, ledger)
        append_archive_entry(entry)
        sync_metrics_row(entry)
        print(f"[main] updated ledger, monthly archive & metrics index ({len(ledger['entries'])} hot entries)")

    return out_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Toutiao 100% GitHub-Native Content Agent")
    parser.add_argument("--mode", choices=["long", "flash"], required=True, help="long=长文, flash=热点微头条")
    parser.add_argument("--track", choices=["auto", "ai", "hot", "stock"], default="auto", help="赛道")
    parser.add_argument("--dry-run", action="store_true", help="仅生成并保存到本地，不发 Issue 不写台账")
    parser.add_argument(
        "--skip-if-slot-done",
        action="store_true",
        help="若当前时间槽位已由本机 Antigravity 完成或当日达 40 篇目标，则自动跳过",
    )
    parser.add_argument(
        "--ignore-daily-cap",
        action="store_true",
        help="强制跳过每日 60 篇硬上限熔断（仅限极端突发手动使用）",
    )
    parser.add_argument(
        "--sprint-only",
        action="store_true",
        help="仅当今日 16:00 爆款冲刺/追打模式开启时才执行（平时自动零消耗跳过）",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run(
        mode=args.mode,
        track_arg=args.track,
        dry_run=args.dry_run,
        skip_if_slot_done=args.skip_if_slot_done,
        ignore_daily_cap=args.ignore_daily_cap,
        sprint_only=args.sprint_only,
    )
