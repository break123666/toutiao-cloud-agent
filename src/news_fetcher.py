from __future__ import annotations

import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Iterable

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, application/json;q=0.9, */*;q=0.8",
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
    ("量子位", "https://www.qbitai.com/feed"),
    ("TechCrunch-AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("36氪", "https://36kr.com/feed"),
]

HOT_FEEDS: list[tuple[str, str]] = [
    (
        "GoogleNews-汽车商业-CN",
        "https://news.google.com/rss/search?q=%E4%B8%AD%E5%9B%BD%E6%B1%BD%E8%BD%A6+OR+%E6%96%B0%E8%83%BD%E6%BA%90%E6%B1%BD%E8%BD%A6+OR+%E8%8A%AF%E7%89%87+OR+%E8%B4%A2%E7%BB%8F+when:1d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-商业头条-CN",
        "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "GoogleNews-国际热点-CN",
        "https://news.google.com/rss/headlines/section/topic/WORLD?hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    ("36氪", "https://36kr.com/feed"),
]

AI_KEYWORDS = (
    "ai", "llm", "gpt", "openai", "claude", "anthropic", "gemini", "deepseek",
    "nvidia", "gpu", "chip", "model", "agent", "算力", "大模型", "人工智能",
    "芯片", "华为", "昇腾", "智驾", "机器人", "开源",
)


@dataclass
class NewsItem:
    source: str
    title: str
    url: str
    published: str
    summary: str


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


def clean_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:320]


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
                summary=clean_html(r.get("content") or ""),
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


def fetch_news(track: str, tavily_api_key: str = "") -> list[NewsItem]:
    feeds = AI_FEEDS if track == "ai" else HOT_FEEDS
    collected: list[NewsItem] = []

    for source_name, url in feeds:
        collected.extend(fetch_rss_feed(source_name, url, limit=7))

    if track == "ai":
        collected.extend(fetch_hacker_news_ai(limit=5))
        if tavily_api_key:
            collected.extend(
                fetch_tavily_news(
                    tavily_api_key,
                    "AI LLM DeepSeek OpenAI Anthropic Nvidia China chip latest news",
                    max_results=6,
                )
            )
    elif tavily_api_key:
        collected.extend(
            fetch_tavily_news(
                tavily_api_key,
                "China EV auto business tech geopolitics breaking news",
                max_results=6,
            )
        )

    return dedup_fetched_items(collected)
