from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from src.config import LLMProvider
from src.daily_ops import build_daily_digest_markdown, build_weekly_review_markdown, update_sprint_mode
from src.dedup import (
    DAILY_HARD_CAP,
    DAILY_TARGET_TOTAL,
    FLASH_SLOTS,
    LONG_SLOTS,
    SPRINT_FLASH_TARGET,
    SPRINT_LONG_TARGET,
    SPRINT_TARGET_TOTAL,
    append_archive_entry,
    check_day_viral_hit,
    compute_slot_id,
    count_day_entries,
    effective_daily_targets,
    filter_fresh_news,
    is_similar_topic,
    is_slot_done,
    load_sprint_status,
    post_day_dir,
    record_entry,
    save_sprint_status,
    sync_metrics_row,
)
from src.github_publisher import format_post_markdown, infer_model_label, sanitize_flash_body
from src.quality_gate import check_draft_quality
from src.llm_client import extract_json_object, generate_structured_json
from src.main import infer_flash_track, infer_long_track, load_viral_playbook
from src.news_fetcher import (
    NewsItem,
    extract_article_body_from_html,
    load_finance_bank_items,
    parse_baidu_hot,
    parse_rss_or_atom,
    parse_thepaper_hot,
    parse_toutiao_hot,
    prioritize_and_filter_items,
)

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
        self.assertEqual(len(LONG_SLOTS), 24)
        self.assertEqual(len(FLASH_SLOTS), 16)
        self.assertEqual(len(LONG_SLOTS) + len(FLASH_SLOTS), DAILY_TARGET_TOTAL)
        self.assertEqual(DAILY_TARGET_TOTAL, 40)
        self.assertEqual(DAILY_HARD_CAP, 60)

        local_slot = compute_slot_id("long", datetime(2026, 12, 25, 9, 0, tzinfo=BJT))
        cloud_slot = compute_slot_id("long", datetime(2026, 12, 25, 9, 15, tzinfo=BJT))
        delayed_cloud = compute_slot_id("long", datetime(2026, 12, 25, 9, 24, tzinfo=BJT))
        self.assertEqual(local_slot, "2026-12-25:long:09")
        self.assertEqual(local_slot, cloud_slot)
        self.assertEqual(local_slot, delayed_cloud)

        half_local = compute_slot_id("long", datetime(2026, 12, 25, 9, 30, tzinfo=BJT))
        half_cloud = compute_slot_id("long", datetime(2026, 12, 25, 9, 45, tzinfo=BJT))
        self.assertEqual(half_local, "2026-12-25:long:0930")
        self.assertEqual(half_local, half_cloud)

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
        self.assertEqual(count_day_entries(ledger, "2026-12-25"), (1, 1, 0))

    def test_sanitize_flash_body_strips_ai_zixun_and_prefix(self) -> None:
        raw = "【AI快讯】OpenAI最新动作来了。\n\n这是一条AI资讯测试。\n\n#AI资讯 #人工智能 #OpenAI"
        cleaned = sanitize_flash_body(raw)
        self.assertFalse(cleaned.startswith("【AI快讯】"))
        self.assertNotIn("AI资讯", cleaned)
        self.assertNotIn("#AI资讯", cleaned)
        self.assertIn("#人工智能 #OpenAI", cleaned)

    def test_monthly_archive_and_metrics_preserve_muse_data(self) -> None:
        import csv
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(post_day_dir(root / "posts", "2026-12-26"), root / "posts" / "2026-12" / "2026-12-26")

            entry = {
                "created_at": "2026-12-26T09:23:25+08:00",
                "slot_id": "2026-12-26:flash:09",
                "author": "local-antigravity",
                "mode": "flash",
                "track": "hot",
                "topic": "娃哈哈停工",
                "title": "娃哈哈停工僵持，没书面方案员工拒复工",
                "source_urls": ["https://example.com/1"],
                "output_file": "posts/2026-12/2026-12-26/flash/0923-test.md",
                "emailed": False,
                "issue_url": "https://github.com/break123666/toutiao-cloud-agent/issues/37",
            }
            arch_path = append_archive_entry(entry, archive_dir=root / "archive")
            self.assertEqual(arch_path.name, "2026-12.jsonl")
            lines = [json.loads(line) for line in arch_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(lines), 1)

            csv_path = sync_metrics_row(entry, metrics_dir=root / "metrics")
            self.assertEqual(csv_path.name, "2026-12.csv")

            # Simulate Muse filling in performance metrics later
            with csv_path.open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(rows[0]["issue_number"], "37")
            self.assertEqual(rows[0]["reads"], "")
            rows[0]["published_to_toutiao"] = "yes"
            rows[0]["reads"] = "18500"
            rows[0]["comments"] = "214"
            rows[0]["updated_by"] = "muse:2026-12-27"
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            # Re-sync metadata after title tweak must preserve Muse metrics untouched
            updated_entry = dict(entry, title="娃哈哈停工僵持，员工拒签口头复工")
            sync_metrics_row(updated_entry, metrics_dir=root / "metrics")
            with csv_path.open("r", encoding="utf-8", newline="") as f:
                rows_after = list(csv.DictReader(f))
            self.assertEqual(len(rows_after), 1)
            self.assertEqual(rows_after[0]["title"], "娃哈哈停工僵持，员工拒签口头复工")
            self.assertEqual(rows_after[0]["reads"], "18500")
            self.assertEqual(rows_after[0]["comments"], "214")
            self.assertEqual(rows_after[0]["updated_by"], "muse:2026-12-27")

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
        self.assertIn("发头条前自查清单", md)
        self.assertIn("Close issue", md)

    def test_prioritize_and_filter_high_ctr_topics(self) -> None:
        raw = [
            NewsItem("S", "龙利鱼拼接肉4招识破假主料", "https://example.com/1", "", "消费科普"),
            NewsItem("S", "299和2999的羽绒服差在哪？拆开吊牌", "https://example.com/2", "", "羽绒服"),
            NewsItem("S", "普通商业资讯标题", "https://example.com/3", "", "一般"),
            NewsItem("S", "七旬夫妇在中国人寿投保889万无力续缴", "https://example.com/4", "", "保单贷款"),
            NewsItem("S", "去年巨亏885亿，万科优等生神话破了", "https://example.com/5", "", "股价暴跌"),
            NewsItem("S", "全国出生人口排名出炉", "https://example.com/6", "", "生娃"),
            NewsItem("S", "某市地铁新线开通", "https://example.com/7", "", "交通"),
            NewsItem("S", "某省新增高速公路", "https://example.com/8", "", "交通"),
            NewsItem("S", "某地新建公园开放", "https://example.com/9", "", "生活"),
        ]
        ranked = prioritize_and_filter_items(raw, track="hot")
        titles = [i.title for i in ranked]
        # High-CTR big entity & wallet topics must come first
        self.assertEqual(titles[:3], [
            "七旬夫妇在中国人寿投保889万无力续缴",
            "去年巨亏885亿，万科优等生神话破了",
            "全国出生人口排名出炉",
        ])
        self.assertIn("龙利鱼拼接肉4招识破假主料", titles[:6])
        self.assertIn("龙利鱼拼接肉4招识破假主料", titles)
        self.assertIn("299和2999的羽绒服差在哪？拆开吊牌", titles)

    def test_load_finance_bank_items(self) -> None:
        import tempfile, json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bank.json"
            topic = dict(track="stock", topic="test", status="ready", verified_facts=["x"])
            def load():
                path.write_text(json.dumps({"topics": [topic]}))
                return load_finance_bank_items("stock", bank_path=path)
            self.assertFalse(load())
            topic.update(status="verified", verified_at="2026-12-26")
            self.assertFalse(load())
            topic["source_url"] = "https://example.com/report"
            self.assertEqual(load()[0].url, topic["source_url"])

    def test_missing_zero_and_cross_month(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "2026-11.csv"
            def check(rows):
                path.write_text("date,published_at,toutiao_content_id,published_to_toutiao,reads,impressions,comments\n" + rows)
                return update_sprint_mode("2026-12-01", now_hour_bjt=17, metrics_dir=root,
                                          sprint_path=root/"state.json", log_dir=root)
            prefix = "2026-11-30,2026-11-30T18:00:00Z,abc,"
            self.assertFalse(check(prefix+"no,99999,99999,60")["sprint_active"])
            self.assertFalse(check(prefix+"yes,,,")["sprint_active"])
            self.assertFalse(check(prefix+"yes,0,22,")["sprint_active"])
            st = check((prefix+"yes,0,0,0\n")*2)
            self.assertEqual(st["hourly_snapshot"]["measured_count"], 1)
            self.assertTrue(st["sprint_active"])
            self.assertEqual(st["trigger_source"], "auto_metrics_16h")
            self.assertFalse(st["manual_override"])
            blocked = check(prefix+"yes,,,")
            self.assertFalse(blocked["sprint_active"])
            self.assertEqual(blocked["trigger_source"], "auto_blocked_missing_or_partial_metrics")

    def test_track_schedule_inference(self) -> None:
        # 24 long slots = 20 hot + 2 stock + 2 ai (~10% finance/stock wide-test ratio)
        ai_long_count = sum(
            1 for h, m in LONG_SLOTS if infer_long_track(datetime(2026, 12, 24, h, m, tzinfo=BJT)) == "ai"
        )
        stock_long_count = sum(
            1 for h, m in LONG_SLOTS if infer_long_track(datetime(2026, 12, 24, h, m, tzinfo=BJT)) == "stock"
        )
        hot_long_count = sum(
            1 for h, m in LONG_SLOTS if infer_long_track(datetime(2026, 12, 24, h, m, tzinfo=BJT)) == "hot"
        )
        self.assertEqual(ai_long_count, 2)
        self.assertEqual(stock_long_count, 2)
        self.assertEqual(hot_long_count, 20)
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 9, 30, tzinfo=BJT)), "stock")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 15, 0, tzinfo=BJT)), "stock")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 14, 0, tzinfo=BJT)), "ai")
        self.assertEqual(infer_long_track(datetime(2026, 12, 24, 19, 0, tzinfo=BJT)), "hot")

        # 16 flash slots = 12 hot + 2 stock + 2 ai (total stock = 4/40 = 10%)
        ai_flash_count = sum(
            1 for h, m in FLASH_SLOTS if infer_flash_track(datetime(2026, 12, 24, h, m, tzinfo=BJT)) == "ai"
        )
        stock_flash_count = sum(
            1 for h, m in FLASH_SLOTS if infer_flash_track(datetime(2026, 12, 24, h, m, tzinfo=BJT)) == "stock"
        )
        hot_flash_count = sum(
            1 for h, m in FLASH_SLOTS if infer_flash_track(datetime(2026, 12, 24, h, m, tzinfo=BJT)) == "hot"
        )
        self.assertEqual(ai_flash_count, 2)
        self.assertEqual(stock_flash_count, 2)
        self.assertEqual(hot_flash_count, 12)

    def test_load_viral_playbook(self) -> None:
        from pathlib import Path
        content = load_viral_playbook()
        self.assertIn("今日头条动态爆款大脑", content)
        self.assertGreater(len(content), 200)
        self.assertEqual(load_viral_playbook(Path("/nonexistent/playbook.md")), "")

    def test_viral_sprint_check_and_targets(self) -> None:
        import csv
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sprint_file = root / "sprint_status.json"
            self.assertEqual(effective_daily_targets("2026-12-26", path=sprint_file), (40, 24, 16))
            self.assertIsNone(check_day_viral_hit("2026-12-26", metrics_dir=root / "metrics"))

            # Activate 16:00 sprint -> targets expand automatically
            save_sprint_status(
                {"date": "2026-12-26", "mode": "sprint", "sprint_active": True, "winner_title": ""},
                path=sprint_file,
            )
            self.assertEqual(
                effective_daily_targets("2026-12-26", path=sprint_file),
                (SPRINT_TARGET_TOTAL, SPRINT_LONG_TARGET, SPRINT_FLASH_TARGET),
            )
            # Next day resets cleanly back to normal 40
            self.assertEqual(effective_daily_targets("2026-12-27", path=sprint_file), (40, 24, 16))
            self.assertFalse(load_sprint_status("2026-12-27", path=sprint_file)["sprint_active"])

            # Simulate Muse recording a viral hit in metrics CSV
            metrics_dir = root / "metrics"
            metrics_dir.mkdir(parents=True, exist_ok=True)
            csv_path = metrics_dir / "2026-12.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["issue_number", "date", "title", "published_to_toutiao", "impressions", "reads", "comments"])
                w.writeheader()
                w.writerow({"issue_number": "40", "date": "2026-12-26", "title": "隆基复盘", "published_to_toutiao": "yes", "impressions": "68000", "reads": "14200", "comments": "95"})
            hit = check_day_viral_hit("2026-12-26", metrics_dir=metrics_dir)
            self.assertIsNotNone(hit)
            self.assertEqual(hit["issue_number"], "40")

    def test_hourly_muse_sync_state_machine(self) -> None:
        import csv
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metrics_dir = root / "metrics"
            metrics_dir.mkdir(parents=True, exist_ok=True)
            sprint_file = root / "sprint_status.json"
            csv_path = metrics_dir / "2026-12.csv"

            def write_rows(rows: list[dict[str, str]]) -> None:
                with csv_path.open("w", encoding="utf-8", newline="") as f:
                    w = csv.DictWriter(
                        f,
                        fieldnames=["issue_number", "date", "title", "published_to_toutiao", "impressions", "reads", "comments"],
                    )
                    w.writeheader()
                    w.writerows(rows)

            # 1) 11:00 no metrics yet -> watch (not sprint), rotates strategy bucket + writes audit log
            log_dir = root / "iteration_log"
            write_rows([{"issue_number": "40", "date": "2026-12-26", "title": "隆基复盘", "published_to_toutiao": "yes", "impressions": "1200", "reads": "180", "comments": "2"}])
            st = update_sprint_mode("2026-12-26", now_hour_bjt=11, metrics_dir=metrics_dir, sprint_path=sprint_file, log_dir=log_dir)
            self.assertEqual(st["mode"], "watch")
            self.assertFalse(st["sprint_active"])
            b1 = st["strategy_bucket"]
            self.assertTrue(bool(b1))

            # 2) 13:00 rising signal -> rising, rotates to next strategy bucket
            write_rows([{"issue_number": "40", "date": "2026-12-26", "title": "隆基复盘", "published_to_toutiao": "yes", "impressions": "22000", "reads": "4200", "comments": "18"}])
            st = update_sprint_mode("2026-12-26", now_hour_bjt=13, metrics_dir=metrics_dir, sprint_path=sprint_file, log_dir=log_dir)
            self.assertEqual(st["mode"], "rising")
            self.assertEqual(st["rising_issue"], "40")
            self.assertNotEqual(st["strategy_bucket"], b1)
            self.assertFalse(st["sprint_active"])

            # 3) Manual sprint triggered early -> preserved on next hourly check before 16:00
            st = update_sprint_mode("2026-12-26", force_mode="sprint", now_hour_bjt=14, metrics_dir=metrics_dir, sprint_path=sprint_file, log_dir=log_dir)
            self.assertEqual(st["mode"], "sprint")
            self.assertTrue(st["sprint_active"])
            st = update_sprint_mode("2026-12-26", now_hour_bjt=15, metrics_dir=metrics_dir, sprint_path=sprint_file, log_dir=log_dir)
            self.assertEqual(st["mode"], "sprint")
            self.assertTrue(st["sprint_active"])

            # 4) 16:00 without viral hit -> auto sprint even from clean state
            sprint_file.unlink()
            st = update_sprint_mode("2026-12-26", now_hour_bjt=16, metrics_dir=metrics_dir, sprint_path=sprint_file, log_dir=log_dir)
            self.assertEqual(st["mode"], "sprint")
            self.assertTrue(st["sprint_active"])

            # 5) Viral hit logged by Muse at ANY hour -> flips immediately to followup
            write_rows([{"issue_number": "40", "date": "2026-12-26", "title": "隆基复盘", "published_to_toutiao": "yes", "impressions": "78000", "reads": "14800", "comments": "88"}])
            st = update_sprint_mode("2026-12-26", now_hour_bjt=12, metrics_dir=metrics_dir, sprint_path=sprint_file, log_dir=log_dir)
            self.assertEqual(st["mode"], "followup")
            self.assertTrue(st["sprint_active"])
            self.assertEqual(st["winner_issue"], "40")

            # 6) Weekly deep review report joins metrics + iteration log + model leaderboard
            report = build_weekly_review_markdown("2026-12-26", days=7, metrics_dir=metrics_dir, log_dir=log_dir)
            self.assertIn("周度深度复盘报告", report)
            self.assertIn("三模型赛马战绩对比", report)
            self.assertIn("隆基复盘", report)
            self.assertIn("留痕决策记录**：`6` 条", report)
            self.assertEqual(infer_model_label("local/doubao-2.1-pro"), "模型:豆包")
            self.assertEqual(infer_model_label("cloud/modelscope:deepseek-ai/DeepSeek-V4.1-Flash"), "模型:DeepSeek")
            self.assertEqual(infer_model_label("local-antigravity"), "模型:Antigravity")

    def test_pre_publish_quality_gate(self) -> None:
        # Bad watery / AI-slop / stock-advice draft must be caught
        bad_issues = check_draft_quality(
            mode="flash",
            track="stock",
            title="震惊！快来看这个重磅来袭",
            body="【AI快讯】综上所述，值得注意的是，赋能行业重塑格局，建议买入抓紧上车。",
        )
        self.assertGreaterEqual(len(bad_issues), 4)

        # Good concrete human-sounding flash post must pass with 0 issues
        good_flash = (
            "寒潮蓝色预警挂着，中东部这波降温6到12度，晚上进屋跟钻冰窖似的。好多人舍不得开空调制热，"
            "扭头把2000W小太阳搬出来烤，一心想省电费，结果月底账单更扎心。\n\n"
            "先摊开算。1.5匹变频空调走热泵原理，一晚10小时耗电6到9度，按0.55元算也就3.3到5块。\n\n"
            "2000W小太阳是电阻发热，连开10小时吃15到20度电，一晚8.25到11块，一个月差出150多块。\n\n"
            "今晚你选空调还是小太阳？\n\n#寒潮蓝色预警 #取暖电费 #冬季取暖"
        )
        self.assertEqual(
            check_draft_quality(
                mode="flash",
                track="hot",
                title="一晚差6块钱，空调制热竟比油汀省电",
                body=good_flash,
            ),
            [],
        )

    def test_build_daily_digest_markdown(self) -> None:
        ledger = {
            "version": 1,
            "entries": [
                {
                    "created_at": "2026-12-25T18:51:00+08:00",
                    "slot_id": "2026-12-25:long:19",
                    "author": "local-antigravity",
                    "mode": "long",
                    "track": "hot",
                    "title": "7天后买车改零售征税",
                    "issue_url": "https://github.com/break123666/toutiao-cloud-agent/issues/13",
                },
                {
                    "created_at": "2026-12-25T18:24:00+08:00",
                    "slot_id": "2026-12-25:flash:18",
                    "author": "cloud/modelscope",
                    "mode": "flash",
                    "track": "ai",
                    "title": "字节大模型原负责人传离职",
                    "issue_url": "https://github.com/break123666/toutiao-cloud-agent/issues/8",
                },
            ],
        }
        md, n_long, n_flash = build_daily_digest_markdown(ledger, "2026-12-25")
        self.assertEqual((n_long, n_flash), (1, 1))
        self.assertIn("[#13]", md)
        self.assertIn("[#8]", md)
        self.assertIn("今日总产出**：**2 篇**", md)

    def test_parse_domestic_hot_boards(self) -> None:
        tt_payload = {
            "data": [
                {"ClusterId": 12345, "Title": "2027年起小汽车改零售征消费税", "HotValue": "5120000", "Label": "hot"},
                {"ClusterId": 12346, "Title": "英伟达AI芯片出口新动态", "HotValue": "4100000", "Label": "new"},
            ]
        }
        tt_all = parse_toutiao_hot(tt_payload, limit=10, ai_only=False)
        self.assertEqual(len(tt_all), 2)
        self.assertEqual(tt_all[0].url, "https://www.toutiao.com/trending/12345/")
        tt_ai = parse_toutiao_hot(tt_payload, limit=10, ai_only=True)
        self.assertEqual([i.title for i in tt_ai], ["英伟达AI芯片出口新动态"])

        bd_payload = {
            "data": {
                "cards": [
                    {
                        "content": [
                            {
                                "content": [
                                    {"isTop": True, "word": "置顶宣传", "url": "https://m.baidu.com/s?word=top"},
                                    {"isTop": False, "word": "央视起底社保挂靠代缴", "desc": "民生热点", "url": "https://m.baidu.com/s?word=sb"},
                                    {"isTop": False, "word": "国产大模型新突破", "desc": "AI进展", "url": "https://m.baidu.com/s?word=ai"},
                                ]
                            }
                        ]
                    }
                ]
            }
        }
        bd_all = parse_baidu_hot(bd_payload, limit=10, ai_only=False)
        self.assertEqual(len(bd_all), 2)
        self.assertEqual(bd_all[0].title, "央视起底社保挂靠代缴")
        bd_ai = parse_baidu_hot(bd_payload, limit=10, ai_only=True)
        self.assertEqual([i.title for i in bd_ai], ["国产大模型新突破"])

        pp_payload = {
            "data": {
                "financialInformationNews": [
                    {"contId": "34787233", "name": "消费税零售环节改革落地", "pubTimeNew": "3分钟前", "nodeInfo": {"name": "澎湃快讯"}},
                ],
                "hotNews": [
                    {"contId": "34787233", "name": "消费税零售环节改革落地", "pubTimeNew": "3分钟前"},
                    {"contId": "34778310", "name": "华为AI芯片最新进展", "pubTimeNew": "10分钟前", "interactionNum": "119"},
                ],
            }
        }
        pp_all = parse_thepaper_hot(pp_payload, limit=10, ai_only=False)
        self.assertEqual(len(pp_all), 2)
        self.assertEqual(pp_all[0].url, "https://www.thepaper.cn/newsDetail_forward_34787233")
        pp_ai = parse_thepaper_hot(pp_payload, limit=10, ai_only=True)
        self.assertEqual([i.title for i in pp_ai], ["华为AI芯片最新进展"])


if __name__ == "__main__":
    unittest.main()
