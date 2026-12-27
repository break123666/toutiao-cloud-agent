import unittest, csv, tempfile
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import patch
from src import desk
from src.desk_review import review
from src.dedup import BJT
from src.publish_local import publish_local
from src.main import run

class DeskTests(unittest.TestCase):
    def test_release(self):
        self.assertEqual(desk.plan(datetime(2026,12,26,17,tzinfo=BJT)),([],[]))
        now=datetime(2026,12,27,tzinfo=BJT)
        seen=set()
        batches=set()
        for m in range(0,1440,5):
            b,d=desk.plan(now+timedelta(minutes=m))
            batches.update(b)
            self.assertLessEqual(len(d),1)
            seen.update(d)
        self.assertEqual(batches,{0,1,2,3,4,5})
        self.assertEqual(len(seen),30)
        self.assertEqual(sum(s[1]=='long' for s in desk.SLOTS),20)
        self.assertEqual(sum(s[1]=='flash' for s in desk.SLOTS),10)

    def test_fast_lane(self):
        now=datetime(2026,12,27,13,0,tzinfo=BJT)
        hot=dict(heat_level='H2',direction='民生政策',approved_at='2026-12-27T12:15+08:00')
        self.assertEqual(desk.fast_status(hot,now),'release')
        self.assertEqual(desk.fast_status(dict(hot,heat_level='NA',direction='热点短评'),now),'release')
        self.assertEqual(desk.fast_status(dict(hot,approved_at='2026-12-27T10:30+08:00'),now),'expired')
        self.assertIsNone(desk.fast_status(dict(hot,heat_level='NA'),now))
        self.assertIsNone(desk.fast_status(dict(heat_level='H2'),now))

    def test_retired(self):
        self.assertIsNone(run('long','auto',False,False,ignore_daily_cap=True))
        self.assertIsNone(publish_local(mode='flash',track='hot',title='x',topic='x',
                           body_file=Path('nonexistent'),alt_titles=[],source_urls=[],dry_run=False,
                           push_git=False,ignore_daily_cap=True))

    def test_title_and_evidence(self):
        items={'0':dict(text='材料'*330,title='原报道',url='https://example.org/news')}
        row=dict(id='0',slot='0720',title='测试超长标题'*6,body=('测试正文。'*18+'\n\n')*3,
                 alts=['同一笔费用究竟该由谁付','原来还要再多算这一笔钱'],angle='费用',structure='算例',comparison='待核')
        v=desk.valid(dict(drafts=[row,row]),items,0,[])
        self.assertEqual(len(v),1)
        self.assertEqual(v['0720']['title'],row['alts'][0])
        self.assertFalse(desk.valid(dict(drafts=[dict(row,id='9')]),items,0,[]))
        self.assertFalse(desk.valid(dict(drafts=[dict(row,body='建议买入'+row['body'])]),items,0,[]))
        self.assertFalse(desk.valid(dict(drafts=[row]),items,1,[]))

    def test_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'observations').mkdir()
            (root/'2026-12.csv').write_text('issue_number,published_to_toutiao,toutiao_content_id,mode,published_at\n1,yes,c,long,2026-12-31T20:00:00+08:00\n')
            (root/'observations/2027-01-02.csv').write_text('toutiao_content_id,measured_at,impressions,reads\nc,2027-01-02T19:59:00+08:00,40,1\nc,2027-01-02T20:01:00+08:00,50,2\nc,2027-01-02T20:15:00+08:00,60,3\n')
            r=review(root)
            self.assertEqual(r['48小时_按北京发布日期与体裁'][0]['汇总']['总阅读'],2)

    def test_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'2026-12.csv').write_text("date,issue_number,published_to_toutiao,review_notes\n2026-12-30,1,yes,复测标题动词\n2026-12-30,2,yes,下次保留涨粉数\n2026-12-30,3,,下次改动\n")
            self.assertEqual(desk.review_notes("2027-01-01",root),[["","1","复测标题动词"]])

    def test_sources_expanded_hosts_and_hot_board_boost(self):
        from src.news_fetcher import NewsItem
        mock_pool=[
            NewsItem('今日头条热榜','居民医保家庭共济代缴新规','https://www.toutiao.com/trending/1/','','',heat_score=6500000,heat_label='头条热度650.0万',board_rank=1,board_size=30),
            NewsItem('今日头条热榜','春节假期银行停业安排','https://www.toutiao.com/trending/2/','','',heat_score=6000000,heat_label='头条热度600.0万',board_rank=2,board_size=30),
            NewsItem('今日头条热榜','某明星官宣恋情上热搜','https://www.toutiao.com/trending/3/','','',heat_score=9000000,heat_label='头条热度900.0万',board_rank=3,board_size=30),
            NewsItem('中新网-财经','国家医保局明确居民医保家庭共济代缴细则，每人400元','https://www.chinanews.com.cn/cj/2026/12-26/1.shtml','','摘要','国家医保局宣布居民医保每人缴费400元，断缴将面临等待期争议，直接影响参保人看病报销。'*12),
            NewsItem('界面新闻','观阅山海，鉴见高端海居','https://www.jiemian.com/article/99.html','','摘要','高端海居项目展示。'*50),
            NewsItem('新浪科技消费','开元名都强制下载App才能住房乘梯，消费者投诉退费难','https://finance.sina.com.cn/roll/2026-12-26/1.shtml','','摘要','酒店被曝强制消费者下载App才能乘梯，退费300元引发维权争议，公司回应正在调整。'*12),
            NewsItem('新浪娱乐','某明星综艺红毯生图曝光','https://news.sina.com.cn/s/2026/1.shtml','','摘要','正文'*400),
            # Red-team anti-gaming tests from ChatGPT audit:
            NewsItem('中新网-社会','春节假期景点游览安排','https://www.chinanews.com.cn/sh/2026/12-26/2.shtml','','摘要','景区发布春节假期游览通知，天气晴好欢迎游客。'*20),
            NewsItem('中新网-社会','某县发布通知','https://www.chinanews.com.cn/sh/2026/12-26/3.shtml','','摘要','2026年 2026年 2026年 2026年 2026年 大众平安过节。'*30),
        ]
        with patch('src.desk.fetch_news',return_value=mock_pool), \
             patch('src.desk.fetch_cross_source_coverage',return_value=['交叉报道1']) as mock_cross:
            res=desk.sources({'version':1,'entries':[]})
        titles=[v['title'] for v in res.values()]
        # 1. Pure PR soft-ad and zero-value year-spam/holiday-mismatch MUST NOT enter candidates
        self.assertNotIn('观阅山海，鉴见高端海居', titles)
        self.assertNotIn('某县发布通知', titles)
        self.assertNotIn('春节假期景点游览安排', titles)
        self.assertTrue(all('明星' not in t for t in titles))
        # 2. Hot-board matched Beta + independent Alpha both enter with EQUAL cross-source coverage
        by_title={v['title']:v for v in res.values()}
        med=by_title['国家医保局明确居民医保家庭共济代缴细则，每人400元']
        hotel=by_title['开元名都强制下载App才能住房乘梯，消费者投诉退费难']
        self.assertEqual(med['pool'], 'beta')
        self.assertEqual(med['heat_level'], 'H2')
        self.assertEqual(hotel['pool'], 'alpha')
        self.assertEqual(hotel['heat_level'], 'NA')
        self.assertEqual(hotel['related'], ['交叉报道1'])
        self.assertEqual(mock_cross.call_count, len(res))
        # 3. Verify synthetic year-spam + ambiguous brand words cannot game score_candidate
        spam_item=NewsItem('中新网-社会','某县发布通知','https://www.chinanews.com.cn/sh/2026/12-26/3.shtml','','','2026年 '*5 + '大众平安。'*40)
        spam_ev=desk.score_candidate(spam_item, mock_pool[:2])
        self.assertLess(spam_ev['value_score'], 20)
        self.assertNotIn('known_entity', spam_ev['evidence'])
        self.assertNotIn('meaningful_number', spam_ev['evidence'])
        # 4. Verify holiday substring does not falsely match different event
        holiday_item=NewsItem('中新网-社会','春节假期景点游览安排','https://www.chinanews.com.cn/sh/2026/12-26/2.shtml','','','景区公告。'*40)
        holiday_ev=desk.score_candidate(holiday_item, mock_pool[:2])
        self.assertFalse(holiday_ev['hot_hit'])
        self.assertEqual(holiday_ev['heat_level'], 'NA')
        # 5. Alpha slots rotate by day instead of hard-locking to fixed times
        self.assertNotEqual(desk.alpha_slots_for_day('2026-12-27'), desk.alpha_slots_for_day('2026-12-28'))

    def test_block_vague_subject_and_foreign_jargon(self):
        from src.quality_gate import check_draft_quality
        from src.news_fetcher import NewsItem
        # Exact incident #64 title ("巨头" hidden subject) & foreign jargon body must be hard-blocked
        bad_issues = check_draft_quality(
            mode='long',
            track='hot',
            title='被盗8640万美元，巨头嘴里怎么成了少量？',
            body='Coinbase 安全官 Jeff Lunglhofer 称少量，Binance Holdings Ltd. 与 Chainalysis 和 CrowdStrike 数据显示。' + '测试正文。' * 300,
        )
        self.assertTrue(any('藏主语' in x for x in bad_issues))
        self.assertTrue(any('英文' in x for x in bad_issues))
        # Financial jargon like "现金流" in title must be hard-blocked; plain sharp title passes
        jargon_issues = check_draft_quality(
            mode='long',
            track='hot',
            title='年现金流超5000万，河南麦当劳咋欠薪停摆？',
            body='测试正文内容。' * 250,
        )
        self.assertTrue(any('黑话' in x for x in jargon_issues))
        plain_issues = check_draft_quality(
            mode='long',
            track='hot',
            title='麦当劳都能干到发不出工资！河南100多家店，被总部收回了',
            body='测试正文内容。' * 250,
        )
        self.assertEqual(plain_issues, [])
        # Overseas crypto news must be filtered out before entering candidate pool
        crypto_pool = [
            NewsItem('新浪财经', 'Coinbase圣诞日遭攻击 加密盗窃破百亿美元', 'https://finance.sina.com.cn/stock/1.shtml', '', '加密货币交易所被盗8640万美元', 'Coinbase 加密货币稳定币被盗' * 80),
        ]
        with patch('src.desk.fetch_news', return_value=crypto_pool), \
             patch('src.desk.fetch_cross_source_coverage', return_value=[]):
            res = desk.sources({'version': 1, 'entries': []})
        self.assertEqual(res, {})
