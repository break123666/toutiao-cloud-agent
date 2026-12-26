from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .config import FINANCE_BANK_PATH

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, text/html, application/json;q=0.9, */*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

AI_FEEDS: list[tuple[str, str]] = [
    (
        "GoogleNews-AI-CN",
        "https://news.google.com/rss/search?q=%E4%BA%BA%E5%B7%A5%E6%99%BA%E8%83%BD+OR+%E5%A4%A7%E6%A8%A1%E5%9E%8B+OR+DeepSeek+OR+OpenAI+OR+AI%E8%8A%AF%E7%89%87+when:1d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-AI-EN",
        "https://news.google.com/rss/search?q=(OpenAI+OR+Anthropic+OR+DeepSeek+OR+Nvidia+AI+OR+Gemini+AI)+when:1d&hl=en-US&gl=US&ceid=US:en",
    ),
    ("IT之家", "https://www.ithome.com/rss/"),
    ("量子位", "https://www.qbitai.com/feed"),
    ("TechCrunch-AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("36氪", "https://36kr.com/feed"),
]

HOT_FEEDS: list[tuple[str, str]] = [
    (
        "GoogleNews-民生钱包-CN",
        "https://news.google.com/rss/search?q=%E5%85%BB%E8%80%81%E9%87%91+OR+%E5%8C%BB%E4%BF%9D+OR+%E5%AD%98%E6%AC%BE%E5%88%A9%E7%8E%87+OR+%E6%B2%B9%E4%BB%B7+OR+%E7%A4%BE%E4%BF%9D+OR+%E6%B6%88%E8%B4%B9%E7%A8%8E+OR+%E4%B8%AA%E7%A8%8E+OR+%E6%88%BF%E8%B4%B7+when:1d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-民生痛点-CN",
        "https://news.google.com/rss/search?q=%E7%89%A9%E4%B8%9A%E8%B4%B9+OR+%E5%81%9C%E8%BD%A6%E4%BD%8D+OR+%E9%AB%98%E9%80%9F%E5%85%8D%E8%B4%B9+OR+%E9%A4%90%E9%A5%AE%E5%85%B3%E5%BA%97+OR+%E9%BB%84%E9%87%91%E4%BB%B7%E6%A0%BC+OR+%E8%A3%81%E5%91%98+OR+%E7%BD%91%E7%BA%A6%E8%BD%A6+when:1d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-汽车商业-CN",
        "https://news.google.com/rss/search?q=%E6%96%B0%E8%83%BD%E6%BA%90%E6%B1%BD%E8%BD%A6+OR+%E8%BD%A6%E4%BC%81+OR+%E8%B4%A2%E6%8A%A5+OR+%E9%80%80%E5%B8%82+OR+%E9%A6%96%E5%AF%8C+OR+%E6%A5%BC%E5%B8%82+when:1d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-商业头条-CN",
        "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-国际热点-CN",
        "https://news.google.com/rss/headlines/section/topic/WORLD?hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    ("中新网-财经", "https://www.chinanews.com.cn/rss/finance.xml"),
    ("中新网-社会", "https://www.chinanews.com.cn/rss/society.xml"),
    ("界面新闻", "https://a.jiemian.com/index.php?m=article&a=rss"),
    ("36氪", "https://36kr.com/feed"),
]

STOCK_FEEDS: list[tuple[str, str]] = [
    (
        "GoogleNews-白马股复盘-CN",
        "https://news.google.com/rss/search?q=A%E8%82%A1+OR+%E7%99%BD%E9%A9%AC%E8%82%A1+OR+%E5%B8%82%E5%80%BC%E8%92%B8%E5%8F%91+OR+%E4%B8%9A%E7%BB%A9%E5%8F%98%E8%84%B8+OR+%E9%80%80%E5%B8%82+OR+%E9%9D%A2%E5%80%BC%E9%80%80%E5%B8%82+when:2d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-股市热点-CN",
        "https://news.google.com/rss/search?q=%E8%82%A1%E5%B8%82+OR+%E8%B7%8C%E5%81%9C+OR+%E5%87%8F%E6%8C%81+OR+%E4%BA%8F%E6%8D%9F+OR+%E5%95%86%E8%AA%89%E5%87%8F%E5%80%BC+OR+%E8%B4%A2%E6%8A%A5%E7%88%86%E9%9B%B7+when:2d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-明星企业跌落-CN",
        "https://news.google.com/rss/search?q=%E8%8C%85%E5%8F%B0+OR+%E5%85%89%E4%BC%8F+OR+%E5%8C%BB%E8%8D%AF%E8%82%A1+OR+%E5%9C%B0%E4%BA%A7%E8%82%A1+OR+%E5%B7%A8%E4%BA%8F+OR+%E5%80%BA%E5%8A%A1%E8%BF%9D%E7%BA%A6+when:2d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-商业头条-CN",
        "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
]

AI_KEYWORDS = (
    "ai", "llm", "gpt", "openai", "claude", "anthropic", "gemini", "deepseek",
    "nvidia", "gpu", "chip", "model", "agent", "算力", "大模型", "人工智能",
    "芯片", "华为", "昇腾", "智驾", "自动驾驶", "机器人", "开源", "英伟达",
    "马斯克", "豆包", "千问", "智能体",
)

# 软排序信号（仅作优先级参考，取消关键词一刀切，保留探索题出稿机会）
HIGH_CTR_BOOST_KEYWORDS = (
    "万科", "智飞", "隆基", "中免", "长春高新", "茅台", "宁德", "比亚迪", "恒大", "绿地",
    "娃哈哈", "中国人寿", "平安", "银行", "央企", "国企", "巨头", "首富", "大厂",
    "社保", "养老金", "医保", "退休", "延迟退休", "出生人口", "生娃", "生育", "人口",
    "消费税", "个税", "车船税", "房贷", "利率", "存款", "保单", "保险", "投保", "物业",
    "退市", "巨亏", "亏损", "市值", "股价", "暴跌", "腰斩", "股东", "警示函", "停工",
    "裁员", "欠薪", "降薪", "违约", "债务", "倒闭", "破产", "法拍", "断供",
    "零售", "商超", "闭店", "房租", "小店", "实体店", "就业", "招工", "外卖", "老字号",
    "租金", "托育", "教育支出", "医疗", "装修",
)

LOW_CTR_DEMOTE_KEYWORDS = (
    "龙利鱼", "拼接肉", "羽绒服", "吊牌", "韩代", "代购", "办卡跑路", "预付制", "理发店",
    "护工", "食谱", "做法", "养生", "穿衣", "取暖神器", "小太阳", "防骗指南", "识破",
    "几个妙招", "4招", "5招", "选购指南", "AI工牌", "避坑指南", "消费科普",
)


def load_finance_bank_items(
    track: str,
    mode: str = "",
    bank_path: Path = FINANCE_BANK_PATH,
) -> list[NewsItem]:
    """Load verified high-CTR finance reserve topics from data/finance_topic_bank.json."""
    if track == "ai" or not bank_path.exists():
        return []
    try:
        payload = json.loads(bank_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[news_fetcher] skipped finance_topic_bank: {exc}")
        return []

    rows = payload.get("topics") or []
    matched: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("status") != "verified" or not row.get("verified_at"):
            continue
        source = urllib.parse.urlparse(str(row.get("source_url") or ""))
        if source.scheme not in ("https", "http") or not source.hostname or source.path.startswith("/search"):
            continue
        if not row.get("verified_facts"):
            continue
        if row.get("track") != track:
            continue
        matched.append(row)

    # Prefer exact mode matches (long for long slots, flash for flash slots) first
    if mode in ("long", "flash"):
        matched.sort(key=lambda r: 0 if r.get("mode") == mode else 1)

    items: list[NewsItem] = []
    for row in matched:
        topic_id = str(row.get("id") or "").strip()
        entity = str(row.get("entity") or "").strip()
        hook_title = str(row.get("hook_title") or row.get("topic") or "").strip()
        topic = str(row.get("topic") or hook_title).strip()
        if not hook_title:
            continue
        facts = [str(f).strip() for f in (row.get("verified_facts") or []) if str(f).strip()]
        images = [str(i).strip() for i in (row.get("image_ideas") or []) if str(i).strip()]
        angle = str(row.get("angle") or "").strip()
        pinned = str(row.get("pinned_comment") or "").strip()
        source_hint = str(row.get("source_hint") or "公开财报/权威媒体").strip()

        full_lines = [f"【储备库编号】{topic_id} ｜ 实名主体：{entity} ｜ 核心事件：{topic}"]
        if facts:
            full_lines.append("【已核验公开硬数据】")
            full_lines.extend(f"- {f}" for f in facts)
        if angle:
            full_lines.append(f"【独家算账切角与底层规律】{angle}")
        if images:
            full_lines.append("【建议必配3图】" + " / ".join(images))
        if pinned:
            full_lines.append(f"【建议作者置顶神评】{pinned}")
        full_lines.append(f"【公开核验信源】{source_hint}")


        items.append(
            NewsItem(
                source=f"财经爆款储备库({topic_id})",
                title=f"{entity}：{hook_title}" if entity and entity not in hook_title else hook_title,
                url=row["source_url"],
                published=str(row.get("published_at") or "日期待确认"),
                summary=f"{topic}｜{angle}"[:280],
                full_text="\n".join(full_lines),
            )
        )
    return items


def prioritize_and_filter_items(items: list[NewsItem], track: str) -> list[NewsItem]:
    """Boost proven high-CTR entity/wallet topics and demote 0%-CTR generic consumer trivia."""
    if not items or track == "ai":
        return items

    boosted: list[NewsItem] = []
    neutral: list[NewsItem] = []
    demoted: list[NewsItem] = []

    for item in items:
        haystack = f"{item.title} {item.summary}"
        has_boost = any(k in haystack for k in HIGH_CTR_BOOST_KEYWORDS)
        has_demote = any(k in haystack for k in LOW_CTR_DEMOTE_KEYWORDS)
        if has_demote and not has_boost:
            demoted.append(item)
        elif has_boost:
            boosted.append(item)
        else:
            neutral.append(item)

    # Reserve a place in the first six enrichment candidates without adding a model call.
    ordered = boosted + neutral
    if demoted:
        ordered.insert(min(5, len(ordered)), demoted[0])
        ordered.extend(demoted[1:])
    return ordered


@dataclass
class NewsItem:
    source: str
    title: str
    url: str
    published: str
    summary: str
    full_text: str = ""
    related_headlines: list[str] = field(default_factory=list)
    heat_score: int = 0
    heat_label: str = ""
    board_rank: int = 0
    board_size: int = 0


def _http_get_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers=HEADERS, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")


def _http_post_json(url: str, payload: dict, timeout: int = 15) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={**HEADERS, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def clean_html(raw: str, max_len: int = 320) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def extract_article_body_from_html(raw_html: str, max_chars: int = 1800) -> str:
    """Extract readable paragraph text from a news webpage without third-party dependencies."""
    if not raw_html:
        return ""
    cleaned = re.sub(r"<(script|style|noscript|header|footer|nav|aside)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)

    # Prefer <article> subtree if present
    article_match = re.search(r"<article[^>]*>(.*?)</article>", cleaned, flags=re.S | re.I)
    scope = article_match.group(1) if article_match else cleaned

    paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", scope, flags=re.S | re.I)
    kept: list[str] = []
    total = 0
    for p in paragraphs:
        text = clean_html(p, max_len=600)
        if len(text) < 25:
            continue
        if any(noise in text.lower() for noise in ("cookie", "subscribe", "sign up", "all rights reserved", "点击关注", "扫描二维码")):
            continue
        kept.append(text)
        total += len(text)
        if total >= max_chars:
            break

    return "\n".join(kept)[:max_chars]


def fetch_article_full_text(url: str, timeout: int = 8, max_chars: int = 1800) -> str:
    """Best-effort webpage body fetch; skips JS-only search/trending wrappers."""
    skip_markers = ("news.google.com/rss/articles/", "toutiao.com/trending/", "m.baidu.com/s?")
    if not url or any(m in url for m in skip_markers):
        return ""
    try:
        raw_html = _http_get_text(url, timeout=timeout)
        return extract_article_body_from_html(raw_html, max_chars=max_chars)
    except Exception:
        return ""


def fetch_cross_source_coverage(topic_title: str, limit: int = 4) -> list[str]:
    """Search Google News RSS for cross-source coverage of the same headline."""
    # Strip trailing " - 媒体名" suffix before searching
    core = re.split(r"\s+[-—|｜]\s+", topic_title)[0].strip()
    core = re.sub(r"[【】\[\]《》“”\"'!?！？，,。.]", " ", core)
    query_terms = " ".join(core.split()[:6]).strip()
    if len(query_terms) < 4:
        return []
    encoded = urllib.parse.quote(f"{query_terms} when:3d")
    url = f"https://news.google.com/rss/search?q={encoded}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
    related = fetch_rss_feed("CrossSearch", url, limit=limit + 1, timeout=8)
    out: list[str] = []
    for r in related:
        if r.title and r.title != topic_title:
            snippet = f"{r.title}（{r.published or '近期'}）"
            if r.summary and r.summary != r.title:
                snippet += f"：{r.summary[:140]}"
            out.append(snippet)
        if len(out) >= limit:
            break
    return out


def enrich_top_candidates(items: list[NewsItem], top_n: int = 5) -> list[NewsItem]:
    """For long articles, fetch full webpage text and cross-source headlines for top candidates in parallel."""
    head = items[:top_n]

    def _enrich_one(item: NewsItem) -> None:
        if not item.full_text:
            item.full_text = fetch_article_full_text(item.url, timeout=7, max_chars=1500)
        item.related_headlines = fetch_cross_source_coverage(item.title, limit=3)

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(_enrich_one, head))
    return items


def parse_rss_or_atom(xml_text: str, source_name: str, limit: int = 8) -> list[NewsItem]:
    items: list[NewsItem] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for item in root.findall(".//item")[:limit]:
        title = clean_html(item.findtext("title", ""))
        link = (item.findtext("link", "") or "").strip()
        pub = (item.findtext("pubDate", "") or "").strip()
        desc = clean_html(item.findtext("description", ""))
        if title and link:
            items.append(NewsItem(source=source_name, title=title, url=link, published=pub, summary=desc))

    if items:
        return items

    for entry in root.findall(".//{*}entry")[:limit]:
        title = clean_html(entry.findtext("{*}title", ""))
        link_el = entry.find("{*}link")
        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        pub = (entry.findtext("{*}updated", "") or entry.findtext("{*}published", "") or "").strip()
        desc = clean_html(entry.findtext("{*}summary", "") or entry.findtext("{*}content", ""))
        if title and link:
            items.append(NewsItem(source=source_name, title=title, url=link, published=pub, summary=desc))

    return items


def fetch_rss_feed(source_name: str, url: str, limit: int = 8, timeout: int = 12) -> list[NewsItem]:
    try:
        xml_text = _http_get_text(url, timeout=timeout)
        return parse_rss_or_atom(xml_text, source_name, limit=limit)
    except Exception as exc:
        print(f"[news_fetcher] skipped {source_name}: {exc}")
        return []


def fetch_hacker_news_ai(limit: int = 6, timeout: int = 8) -> list[NewsItem]:
    try:
        ids = json.loads(_http_get_text("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=timeout))[:25]
    except Exception as exc:
        print(f"[news_fetcher] skipped HackerNews: {exc}")
        return []

    def _fetch_one(story_id: int) -> NewsItem | None:
        try:
            data = json.loads(
                _http_get_text(f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json", timeout=5)
            )
            title = (data or {}).get("title", "")
            url = (data or {}).get("url") or f"https://news.ycombinator.com/item?id={story_id}"
            if title and any(k in title.lower() for k in AI_KEYWORDS):
                return NewsItem(
                    source="HackerNews",
                    title=title.strip(),
                    url=url.strip(),
                    published="",
                    summary=f"HN score: {data.get('score', 0)}, comments: {data.get('descendants', 0)}",
                )
        except Exception:
            return None
        return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = [item for item in pool.map(_fetch_one, ids) if item is not None]
    return results[:limit]


def fetch_tavily_news(api_key: str, query: str, max_results: int = 6) -> list[NewsItem]:
    if not api_key:
        return []
    try:
        data = _http_post_json(
            "https://api.tavily.com/search",
            {
                "api_key": api_key,
                "query": query,
                "topic": "news",
                "days": 2,
                "max_results": max_results,
            },
            timeout=15,
        )
        results = data.get("results", [])
        return [
            NewsItem(
                source="TavilyNews",
                title=(r.get("title") or "").strip(),
                url=(r.get("url") or "").strip(),
                published=(r.get("published_date") or "").strip(),
                summary=clean_html(r.get("content") or "", max_len=600),
                full_text=clean_html(r.get("raw_content") or r.get("content") or "", max_len=1500),
            )
            for r in results
            if r.get("title") and r.get("url")
        ]
    except Exception as exc:
        print(f"[news_fetcher] skipped Tavily: {exc}")
        return []


def dedup_fetched_items(items: Iterable[NewsItem]) -> list[NewsItem]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    unique: list[NewsItem] = []
    for item in items:
        norm_title = re.sub(r"\W+", "", item.title.lower())
        if item.url in seen_urls or norm_title in seen_titles:
            continue
        seen_urls.add(item.url)
        seen_titles.add(norm_title)
        unique.append(item)
    return unique


def _matches_ai(text: str) -> bool:
    low = (text or "").lower()
    return any(k in low for k in AI_KEYWORDS)


def parse_toutiao_hot(payload: dict, limit: int = 30, ai_only: bool = False) -> list[NewsItem]:
    rows = payload.get("data") or []
    items: list[NewsItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = clean_html(str(row.get("Title") or ""), max_len=140)
        if not title:
            continue
        if ai_only and not _matches_ai(title):
            continue
        cluster_id = str(row.get("ClusterId") or "").strip()
        raw_url = str(row.get("Url") or "").strip()
        url = f"https://www.toutiao.com/trending/{cluster_id}/" if cluster_id else raw_url
        if not url:
            continue
        hot_val = str(row.get("HotValue") or "").strip()
        hot_num = int(re.sub(r"[^\d]", "", hot_val)) if re.search(r"\d", hot_val) else 0
        hot_lbl = f"头条热度{hot_num / 10000:.1f}万" if hot_num >= 10000 else (f"头条热度{hot_num}" if hot_num else "")
        label = str(row.get("Label") or "").strip()
        summary = f"今日头条热榜热度：{hot_val}" + (f"（{label}）" if label else "")
        items.append(
            NewsItem(
                source="今日头条热榜",
                title=title,
                url=url,
                published="实时热榜",
                summary=summary,
                heat_score=hot_num,
                heat_label=hot_lbl,
                board_rank=len(items) + 1,
            )
        )
        if len(items) >= limit:
            break
    n = len(items)
    for it in items:
        it.board_size = n
    return items


def fetch_toutiao_hot(limit: int = 30, ai_only: bool = False, timeout: int = 8) -> list[NewsItem]:
    try:
        raw = _http_get_text("https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc", timeout=timeout)
        return parse_toutiao_hot(json.loads(raw), limit=limit, ai_only=ai_only)
    except Exception as exc:
        print(f"[news_fetcher] skipped 今日头条热榜: {exc}")
        return []


def parse_baidu_hot(payload: dict, limit: int = 25, ai_only: bool = False) -> list[NewsItem]:
    cards = (payload.get("data") or {}).get("cards") or []
    if not cards or not isinstance(cards[0], dict):
        return []
    outer = cards[0].get("content") or []
    rows = outer[0].get("content") if (outer and isinstance(outer[0], dict)) else outer
    items: list[NewsItem] = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("isTop"):
            continue
        title = clean_html(str(row.get("word") or ""), max_len=140)
        desc = clean_html(str(row.get("desc") or ""), max_len=240)
        url = str(row.get("url") or "").strip()
        if not title or not url:
            continue
        if ai_only and not _matches_ai(f"{title} {desc}"):
            continue
        hot_raw = str(row.get("hotScore") or "").strip()
        hot_num = int(re.sub(r"[^\d]", "", hot_raw)) if re.search(r"\d", hot_raw) else 0
        hot_lbl = f"百度热搜指数{hot_num / 10000:.1f}万" if hot_num >= 10000 else (f"百度热搜指数{hot_num}" if hot_num else "")
        items.append(
            NewsItem(
                source="百度实时热搜",
                title=title,
                url=url,
                published="实时热搜",
                summary=desc or "百度实时热搜上榜话题",
                heat_score=hot_num,
                heat_label=hot_lbl,
                board_rank=len(items) + 1,
            )
        )
        if len(items) >= limit:
            break
    n = len(items)
    for it in items:
        it.board_size = n
    return items


def fetch_baidu_hot(limit: int = 25, ai_only: bool = False, timeout: int = 8) -> list[NewsItem]:
    try:
        raw = _http_get_text("https://top.baidu.com/api/board?platform=wise&tab=realtime", timeout=timeout)
        return parse_baidu_hot(json.loads(raw), limit=limit, ai_only=ai_only)
    except Exception as exc:
        print(f"[news_fetcher] skipped 百度实时热搜: {exc}")
        return []


def parse_thepaper_hot(payload: dict, limit: int = 20, ai_only: bool = False) -> list[NewsItem]:
    data = payload.get("data") or {}
    merged = list(data.get("financialInformationNews") or []) + list(data.get("hotNews") or [])
    items: list[NewsItem] = []
    seen_ids: set[str] = set()
    for row in merged:
        if not isinstance(row, dict):
            continue
        cont_id = str(row.get("contId") or "").strip()
        title = clean_html(str(row.get("name") or ""), max_len=140)
        if not cont_id or not title or cont_id in seen_ids:
            continue
        if ai_only and not _matches_ai(title):
            continue
        seen_ids.add(cont_id)
        pub = str(row.get("pubTimeNew") or row.get("pubTime") or "实时").strip()
        node_name = str((row.get("nodeInfo") or {}).get("name") or "澎湃热榜").strip()
        interactions = str(row.get("interactionNum") or "").strip()
        inter_num = int(re.sub(r"[^\d]", "", interactions)) if re.search(r"\d", interactions) else 0
        inter_lbl = f"澎湃互动{inter_num}" if inter_num > 0 else ""
        summary = f"栏目：{node_name}" + (f"，评论互动：{interactions}" if interactions else "")
        items.append(
            NewsItem(
                source="澎湃实时热榜",
                title=title,
                url=f"https://www.thepaper.cn/newsDetail_forward_{cont_id}",
                published=pub,
                summary=summary,
                heat_score=inter_num,
                heat_label=inter_lbl,
                board_rank=len(items) + 1,
            )
        )
        if len(items) >= limit:
            break
    n = len(items)
    for it in items:
        it.board_size = n
    return items


def fetch_thepaper_hot(limit: int = 20, ai_only: bool = False, timeout: int = 8) -> list[NewsItem]:
    try:
        raw = _http_get_text("https://cache.thepaper.cn/contentapi/wwwIndex/rightSidebar", timeout=timeout)
        return parse_thepaper_hot(json.loads(raw), limit=limit, ai_only=ai_only)
    except Exception as exc:
        print(f"[news_fetcher] skipped 澎湃实时热榜: {exc}")
        return []


def fetch_sina_roll(
    lid: int,
    source_name: str,
    limit: int = 10,
    ai_only: bool = False,
    timeout: int = 8,
) -> list[NewsItem]:
    try:
        raw = _http_get_text(
            f"https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid={lid}&k=&num={limit}&page=1",
            timeout=timeout,
        )
        rows = ((json.loads(raw).get("result") or {}).get("data") or [])
        items: list[NewsItem] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = clean_html(str(row.get("title") or ""), max_len=140)
            url = str(row.get("url") or "").strip()
            intro = clean_html(str(row.get("intro") or ""), max_len=240)
            if not title or not url:
                continue
            if ai_only and not _matches_ai(f"{title} {intro}"):
                continue
            items.append(NewsItem(source=source_name, title=title, url=url, published="实时快讯", summary=intro or title))
            if len(items) >= limit:
                break
        return items
    except Exception as exc:
        print(f"[news_fetcher] skipped {source_name}: {exc}")
        return []


def fetch_sina_finance_roll(limit: int = 10, ai_only: bool = False, timeout: int = 8) -> list[NewsItem]:
    return fetch_sina_roll(2516, "新浪财经7x24", limit=limit, ai_only=ai_only, timeout=timeout)


def fetch_wallstreetcn_lives(limit: int = 10, ai_only: bool = False, timeout: int = 8) -> list[NewsItem]:
    try:
        raw = _http_get_text(
            f"https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&client=pc&limit={limit}",
            timeout=timeout,
        )
        rows = ((json.loads(raw).get("data") or {}).get("items") or [])
        items: list[NewsItem] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            body = clean_html(str(row.get("content_text") or ""), max_len=280)
            title = clean_html(str(row.get("title") or body[:60]), max_len=140)
            url = str(row.get("uri") or f"https://wallstreetcn.com/livenews/{row.get('id', '')}").strip()
            if not title or not url:
                continue
            if ai_only and not _matches_ai(f"{title} {body}"):
                continue
            items.append(NewsItem(source="华尔街见闻7x24", title=title, url=url, published="实时电报", summary=body or title))
            if len(items) >= limit:
                break
        return items
    except Exception as exc:
        print(f"[news_fetcher] skipped 华尔街见闻7x24: {exc}")
        return []


def _interleave_buckets(buckets: list[list[NewsItem]]) -> list[NewsItem]:
    merged: list[NewsItem] = []
    max_len = max((len(b) for b in buckets), default=0)
    for idx in range(max_len):
        for bucket in buckets:
            if idx < len(bucket):
                merged.append(bucket[idx])
    return merged


def fetch_news(track: str, tavily_api_key: str = "", mode: str = "", apply_prior_bias: bool = True) -> list[NewsItem]:
    ai_only = track == "ai"
    is_stock = track == "stock"
    feeds = AI_FEEDS if ai_only else (STOCK_FEEDS if is_stock else HOT_FEEDS)
    buckets: list[list[NewsItem]] = []

    bank_items = load_finance_bank_items(track=track, mode=mode)
    if bank_items:
        buckets.append(bank_items)

    with ThreadPoolExecutor(max_workers=12) as pool:
        f_toutiao = pool.submit(fetch_toutiao_hot, 30 if not ai_only else 6, ai_only)
        f_baidu = pool.submit(fetch_baidu_hot, 25 if not ai_only else 5, ai_only)
        f_thepaper = pool.submit(fetch_thepaper_hot, 20 if not ai_only else 5, ai_only)
        f_sina = pool.submit(fetch_sina_finance_roll, 12 if is_stock else (10 if not ai_only else 8), ai_only)
        f_sina_all = pool.submit(fetch_sina_roll, 2509, "新浪实时滚屏", 10, ai_only) if not ai_only and not is_stock else None
        f_sina_tech = pool.submit(fetch_sina_roll, 2515, "新浪科技消费", 8, ai_only) if not ai_only and not is_stock else None
        f_wscn = pool.submit(fetch_wallstreetcn_lives, 10 if is_stock else (8 if not ai_only else 6), ai_only)
        rss_futures = [(name, pool.submit(fetch_rss_feed, name, url, 8)) for name, url in feeds]

        priority_futs = (
            (f_sina, f_wscn, f_toutiao, f_baidu, f_thepaper)
            if is_stock
            else tuple(f for f in (f_toutiao, f_baidu, f_thepaper, f_sina, f_sina_all, f_sina_tech, f_wscn) if f is not None)
        )
        for fut in priority_futs:
            batch = fut.result()
            if batch:
                buckets.append(batch)

        for name, fut in rss_futures:
            batch = fut.result()
            if ai_only and name == "IT之家":
                batch = [item for item in batch if _matches_ai(f"{item.title} {item.summary}")]
            if batch:
                buckets.append(batch)

    if ai_only:
        hn_batch = fetch_hacker_news_ai(limit=5)
        if hn_batch:
            buckets.append(hn_batch)
        if tavily_api_key:
            tv_batch = fetch_tavily_news(
                tavily_api_key,
                "AI LLM DeepSeek OpenAI Anthropic Nvidia China chip latest news",
                max_results=6,
            )
            if tv_batch:
                buckets.append(tv_batch)
    elif is_stock and tavily_api_key:
        tv_batch = fetch_tavily_news(
            tavily_api_key,
            "China A-share blue chip stock plunge earnings loss market cap drop news",
            max_results=6,
        )
        if tv_batch:
            buckets.append(tv_batch)
    elif tavily_api_key:
        tv_batch = fetch_tavily_news(
            tavily_api_key,
            "China tax property fee EV auto economy policy breaking news",
            max_results=6,
        )
        if tv_batch:
            buckets.append(tv_batch)

    deduped = dedup_fetched_items(_interleave_buckets(buckets))
    return prioritize_and_filter_items(deduped, track=track) if apply_prior_bias else deduped
