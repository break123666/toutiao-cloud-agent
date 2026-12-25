from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from src.config import LLMProvider
from src.dedup import compute_slot_id, filter_fresh_news, is_similar_topic, is_slot_done, record_entry
from src.github_publisher import format_post_markdown
from src.llm_client import extract_json_object, generate_structured_json
from src.main import infer_long_track
from src.news_fetcher import NewsItem, extract_article_body_from_html, parse_rss_or_atom

BJT = timezone(timedelta(hours=8))


class TestToutiaoCloudAgent(unittest.TestCase):
    def test_parse_rss_and_atom(self) -> None:
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>DeepSeek 发布新模型</title>
            <link>https://example.com/1</link>
            <pubDate>Thu, 24 Dec 2026 10:00:00 GMT</pubDate>
            <description><![CDATA[<p>重磅开源<b>提速3倍</b></p>]]></description>
          </item>
        </channel></rss>"""
        items = parse_rss_or_atom(rss, "TestRSS")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "DeepSeek 发布新模型")
        self.assertEqual(items[0].summary, "重磅开源 提速3倍")

        atom = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>OpenAI Agent Update</title>
            <link href="https://example.com/2" />
            <updated>2026-12-24T12:00:00Z</updated>
            <summary>Multi-agent safety update</summary>
          </entry>
        </feed>"""
        atom_items = parse_rss_or_atom(atom, "TestAtom")
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0].url, "https://example.com/2")

    def test_extract_article_body_from_html(self) -> None:
        sample_html = """<html><head><script>var x=1;</script></head><body>
        <nav><p>导航栏短字</p></nav>
        <article>
          <p>第一段正文包含超过二十五个字符的详细事实报道与最新行业数据披露，用于验证正文抽取能力。</p>
          <p>请点击关注我们的公众号获取更多资讯，这是应该被过滤掉的噪音段落内容。</p>
          <p>第二段正文继续交代前因后果、财报数字对比以及产业链上下游的真实变化情况。</p>
        </article>
        </body></html>"""
        body = extract_article_body_from_html(sample_html)
        self.assertIn("第一段正文", body)
        self.assertIn("第二段正文", body)
        self.assertNotIn("点击关注", body)
        self.assertNotIn("var x=1", body)

    def test_slot_id_matches_between_local_and_cloud_offset(self) -> None:
        local_slot = compute_slot_id("long", datetime(2026, 12, 25, 8, 0, tzinfo=BJT))
        cloud_slot = compute_slot_id("long", datetime(2026, 12, 25, 8, 15, tzinfo=BJT))
        self.assertEqual(local_slot, "2026-12-25:long:08")
        self.assertEqual(local_slot, cloud_slot)

        flash_local = compute_slot_id("flash", datetime(2026, 12, 25, 14, 20, tzinfo=BJT))
        flash_cloud = compute_slot_id("flash", datetime(2026, 12, 25, 14, 35, tzinfo=BJT))
        self.assertEqual(flash_local, "2026-12-25:flash:14")
        self.assertEqual(flash_local, flash_cloud)

        ledger = {"version": 1, "entries": []}
        self.assertIsNone(is_slot_done(ledger, local_slot))
        record_entry(
            ledger,
            slot_id=local_slot,
            author="local-antigravity",
            mode="long",
            track="ai",
            topic="测试选题",
            title="测试主标题",
            source_urls=[],
            output_file="posts/x.md",
            emailed=False,
        )
        found = is_slot_done(ledger, cloud_slot)
        self.assertIsNotNone(found)
        self.assertEqual(found["author"], "local-antigravity")

    def test_dedup_filters_used_urls_and_similar_titles(self) -> None:
        ledger = {"version": 1, "entries": []}
        record_entry(
            ledger,
            slot_id="2026-12-24:long:08",
            author="cloud-deepseek",
            mode="long",
            track="ai",
            topic="华为盘古算子库开源提速3.5倍",
            title="刚签完芯片封锁令，华为盘古算子库开源提速3.5倍",
            source_urls=["https://example.com/used"],
            output_file="posts/a.md",
            emailed=False,
        )
        items = [
            NewsItem("S", "完全不同标题", "https://example.com/used", "", ""),
            NewsItem("S", "华为盘古算子库低调开源，实测提速3.5倍", "https://example.com/new1", "", ""),
            NewsItem("S", "特斯拉发布全新机器人进展", "https://example.com/new2", "", ""),
        ]
        fresh = filter_fresh_news(items, ledger, lookback_days=7)
        self.assertEqual([i.url for i in fresh], ["https://example.com/new2"])
        self.assertTrue(is_similar_topic("华为盘古算子库开源提速3.5倍", "华为盘古算子库开源提速3.5倍！"))

    def test_extract_json_with_think_and_fence(self) -> None:
        raw = '<think>reasoning here</think>\n```json\n{"headline":"测试标题","body_text":"第一行\n第二行"}\n```'
        parsed = extract_json_object(raw)
        self.assertEqual(parsed["headline"], "测试标题")
        self.assertIn("第二行", parsed["body_text"])

    def test_llm_multi_provider_fallback(self) -> None:
        providers = [
            LLMProvider("modelscope", "https://bad.local/v1", "k1", "m1"),
            LLMProvider("github-models", "https://models.github.ai/inference", "k2", "deepseek/deepseek-v3-0324"),
        ]

        with patch("src.llm_client._call_provider") as mock_call:
            mock_call.side_effect = [RuntimeError("402 quota"), '{"headline":"GitHub Models 成功","body_text":"OK"}']
            data, label = generate_structured_json(providers, system_prompt="sys", user_prompt="usr")
            self.assertEqual(data["headline"], "GitHub Models 成功")
            self.assertEqual(label, "github-models:deepseek/deepseek-v3-0324")

    def test_github_issue_markdown_formatting(self) -> None:
        md = format_post_markdown(
            badge="头条长文 · AI科技（云端自动兜底）",
            title="测试爆款主标题",
            alt_titles=["备选1", "备选2"],
            body_markdown="> 一句金句\n\n### 01 章节\n\n正文内容。",
            source_urls=["https://example.com/news"],
            provider_label="cloud/github-models:deepseek/deepseek-v3-0324",
            slot_id="2026-12-25:long:08",
        )
        self.assertIn("# 测试爆款主标题", md)
        self.assertIn("1. 备选1", md)
        self.assertIn("https://example.com/news", md)
        self.assertIn("Close issue", md)

    def test_track_schedule_inference(self) -> None:
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 7, 0, tzinfo=BJT)), "hot")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 8, 0, tzinfo=BJT)), "hot")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 10, 0, tzinfo=BJT)), "ai")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 11, 0, tzinfo=BJT)), "hot")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 14, 0, tzinfo=BJT)), "ai")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 16, 0, tzinfo=BJT)), "ai")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 18, 0, tzinfo=BJT)), "hot")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 19, 0, tzinfo=BJT)), "ai")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 21, 0, tzinfo=BJT)), "ai")


if __name__ == "__main__":
    unittest.main()
