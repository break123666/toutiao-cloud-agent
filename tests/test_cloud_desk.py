from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import csv, os
from src import cloud_desk as c
from src import dedup
from src.cloud_review import approve, FIELDS, DEEP, GOOGLE

class CloudDeskTest(TestCase):
    def test_clock(self):
        self.assertEqual(set(c.CRONS.values()),set(c.WINDOWS))
        for cron,t in c.CRONS.items():
            m,h=map(int,cron.split()[:2])
            a=datetime(2026,12,28,(h+8)%24,m,tzinfo=c.BJT)
            self.assertTrue(c.allowed(a,t,{}))
            self.assertFalse(c.allowed(a-timedelta(days=1),t,{}))
            self.assertFalse(c.allowed(a+timedelta(minutes=80),t,{}))
            slot=c.slot_key('2026-12-28',t)
            self.assertFalse(c.allowed(a,t,{'entries':[{'slot_id':slot}]}))
            entries=[{'slot_id':slot+str(i),'mode':'long'} for i in range(2)]
            self.assertFalse(c.allowed(a,t,{'entries':entries}))

    def test_require_all(self):
        good={k:True for k in FIELDS}
        good['reason']='来源支持'
        self.assertTrue(approve(good))
        for k in FIELDS:
            for v in (False,None,'true',1):
                self.assertFalse(approve({**good,k:v}))

    def test_source(self):
        evidence='假设原本每份售十元'
        items={'0':dict(text=evidence+'材料'*330,title='某商品启用整箱促销',url='https://example.org/news')}
        row=dict(id='0',title='家里到底吃得下多少份大包装',body=('长短段落。'*75+'\n\n')*3,
                 alts=['同一笔费用究竟该由谁付','原来还要再多算这一笔钱'],angle='费用',structure='推算',comparison='来源标题')
        self.assertIsNone(c.check(row,items,'1130',[])[0])
        row['evidence']=evidence
        self.assertTrue(c.check(row,items,'1130',[])[0])
        row['body']=('材料'*100+'\n\n')*6
        self.assertEqual(c.check(row,items,'1130',[])[1],'extended copying')

    def test_manual_never_publishes(self):
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'workflow_dispatch'}):
            with self.assertRaises(RuntimeError): c.deliver(datetime.now(c.BJT),'1130',{})
            with patch.object(c,'produce',return_value=({'title':'试稿'},'accepted')),patch.object(c,'deliver') as deliver:
                c.main()
                deliver.assert_not_called()

    def test_release_is_exactly_reviewed(self):
        clock=datetime(2026,12,28,11,35,tzinfo=c.BJT)
        d=dict(actual_direction=c.desk.DIRECTIONS['C'],title='测试专用标题需与审稿一致',topic='测试数据',body='原始测试正文',alts=['不能同步的另一个标题'],
               url='https://example.org/source',model=DEEP,angle='反常决策',structure='时间线')
        env=dict(GITHUB_EVENT_NAME='schedule',GITHUB_REF='refs/heads/main',GITHUB_RUN_ATTEMPT='1',TIME_SLOT='35 3 * * *',
                 GITHUB_REPOSITORY='tests/demo',GITHUB_TOKEN='test')
        with TemporaryDirectory() as folder,patch.dict(os.environ,env),patch.object(c,'datetime') as when,patch.object(c.subprocess,'run'),patch.object(c,'create_github_issue',return_value='https://example.org/issues/4') as post:
            when.now.return_value=clock
            root=Path(folder)
            with patch.multiple(c,ROOT_DIR=root,POSTS_DIR=root/'posts',LEDGER_PATH=root/'ledger.json',
                   sync_metrics_row=lambda e:dedup.sync_metrics_row(e,root/'metrics'),
                   append_archive_entry=lambda e:dedup.append_archive_entry(e,root/'archive')):
                self.assertTrue(c.deliver(clock,'1130',d))
                self.assertFalse(c.deliver(clock,'1130',d))
                self.assertEqual(post.call_count,1)
                body=post.call_args.kwargs['issue_body']
                self.assertIn(d['title'],body)
                self.assertIn(d['body'],body)
                self.assertNotIn(d['alts'][0],body)
                with (root/'metrics/2026-12.csv').open() as f:
                    row=next(csv.DictReader(f))
                self.assertEqual(row['issue_number'],'4')
                self.assertEqual(row['direction'],c.desk.DIRECTIONS['C'])

    def test_rotation(self):
        ledger={'entries':[{'actual_direction':'旧稿'}]}
        for key in 'ABCBCAA':
            expected=c.desk.DIRECTIONS[key]
            self.assertEqual(c.desk.trial_direction(ledger),expected)
            ledger['entries'].append({'actual_direction':expected})
        self.assertEqual(c.desk.trial_direction({'entries':[{'actual_direction':c.desk.DIRECTIONS['C']}]}),c.desk.DIRECTIONS['A'])
