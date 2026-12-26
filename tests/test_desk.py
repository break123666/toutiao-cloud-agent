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
        self.assertEqual(batches,{0,1,2})
        self.assertEqual(len(seen),8)
        self.assertEqual(sum(s[1]=='long' for s in desk.SLOTS),4)
        self.assertEqual(sum(s[1]=='flash' for s in desk.SLOTS),4)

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
            (root/'observations/2027-01-01.csv').write_text('toutiao_content_id,measured_at,impressions,reads\nc,2027-01-01T19:59:00+08:00,40,1\nc,2027-01-01T20:01:00+08:00,50,2\nc,2027-01-01T20:15:00+08:00,60,3\n')
            r=review(root)
            self.assertEqual(r['24小时_按北京发布日期与体裁'][0]['汇总']['总阅读'],2)
            self.assertFalse(r['72小时_按北京发布日期与体裁'])

    def test_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'2026-12.csv').write_text("date,issue_number,published_to_toutiao,review_notes\n2026-12-30,1,yes,复测标题动词\n2026-12-30,2,yes,下次保留涨粉数\n2026-12-30,3,,下次改动\n")
            self.assertEqual(desk.review_notes("2027-01-01",root),[["","1","复测标题动词"]])

    def test_sources_expanded_hosts_and_hot_board_boost(self):
        from src.news_fetcher import NewsItem
        mock_pool=[
            NewsItem('今日头条热榜','居民医保家庭共济代缴新规','https://www.toutiao.com/trending/1/','','',heat_score=6500000,heat_label='头条热度650.0万'),
            NewsItem('今日头条热榜','某明星官宣恋情上热搜','https://www.toutiao.com/trending/2/','','',heat_score=9000000,heat_label='头条热度900.0万'),
            NewsItem('中新网-财经','国家医保局明确居民医保家庭共济代缴细则，每人400元','https://www.chinanews.com.cn/cj/2026/12-26/1.shtml','','摘要','医保缴费400元，财政补助724元，断缴等待3个月。'*30),
            NewsItem('界面新闻','广州论坛发布五项成果研判2027全球政经','https://www.jiemian.com/article/99.html','','摘要','论坛开幕致辞。'*60),
            NewsItem('新浪科技消费','开元名都强制下载App才能住房乘梯，消费者投诉退费难','https://finance.sina.com.cn/roll/2026-12-26/1.shtml','','摘要','消费者入住被强制收费与下载App，退费僵持300元。'*30),
            NewsItem('新浪娱乐','某明星综艺红毯生图曝光','https://news.sina.com.cn/s/2026/1.shtml','','摘要','正文'*400),
        ]
        with patch('src.desk.fetch_news',return_value=mock_pool), \
             patch('src.desk.fetch_cross_source_coverage',return_value=[]):
            res=desk.sources({'version':1,'entries':[]})
        self.assertEqual(len(res),3)
        # Hot-board matched high-heat ChinaNews item must rank #1 with real heat score
        self.assertIn('热榜直连',res['0']['source'])
        self.assertIn('650.0万',res['0']['heat'])
        self.assertGreater(res['0']['beta_score'], res['1']['beta_score'])
        # PR/forum fluff must score strictly below real consumer/wallet conflict
        by_title={v['title']:v for v in res.values()}
        self.assertGreater(
            by_title['开元名都强制下载App才能住房乘梯，消费者投诉退费难']['beta_score'],
            by_title['广州论坛发布五项成果研判2027全球政经']['beta_score'],
        )
        # Entertainment noise must be excluded
        self.assertTrue(all('明星' not in v['title'] for v in res.values()))
