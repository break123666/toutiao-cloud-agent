import unittest
from datetime import datetime
from unittest.mock import patch
from src import cloud_desk as cloud, desk
from src.quality_gate import check_draft_quality


class ToutiaoSkill(unittest.TestCase):
    def test_writer_loads_skill_without_user_keyword(self):
        item=dict(title='公司公告',text='公司披露进展'*150,source='公开材料',
                  date='2026-12-31',url='https://example.org',pool='beta')
        with patch.object(desk,'sources',return_value={'1':item}), \
             patch.object(desk,'alpha_slots_for_day',return_value=[]), \
             patch.object(desk,'recent_stats',return_value=[]), \
             patch.object(desk,'review_notes',return_value=[]), \
             patch.object(cloud,'call',return_value={'skip':True}) as call:
            cloud.produce(datetime(2026,12,31,11,35,tzinfo=cloud.BJT),'1130',{'entries':[]})
            system=call.call_args.args[1]
            self.assertIn('双向对账',system)
            self.assertIn('首屏删稿测试',system)
            self.assertIn('actual_direction',system)
            self.assert_voice_samples(system)

    def assert_voice_samples(self, prompt):
        refs = desk.ROOT_DIR / 'skills/toutiao-mimeng/references'
        dialogue = (refs / 'voice-dialogue.md').read_text(encoding='utf-8')
        examples = (refs / 'voice-examples.md').read_text(encoding='utf-8')
        self.assertEqual(prompt.count(dialogue), 1)
        self.assertNotIn(dialogue, desk.editorial_skill())
        for example in examples.split('\n## ')[1:]:
            self.assertNotIn(example.split('\n', 1)[1].strip(), prompt)

    def test_local_writer_uses_dialogue_without_ai_examples(self):
        with patch.object(desk, 'load_ledger', return_value={'entries': []}), \
             patch.object(desk, 'alpha_slots_for_day', return_value=[]), \
             patch.object(desk.subprocess, 'run') as run:
            run.return_value.stdout = '{"drafts":[]}'
            desk.compose(datetime(2027, 1, 1, tzinfo=desk.BJT), desk.SLOTS[0][3],
                         {}, [], [], None)
            self.assert_voice_samples(run.call_args.args[0][-1])

    def test_reader_age(self):
        for title,blocked in [('５０ 岁的人看苏宁',True),('五十岁看苏宁',True),
                              ('苏宁花了50亿元吗',False),('150岁的老字号',False)]:
            issues=check_draft_quality(mode='long',track='hot',title=title,body='')
            self.assertEqual(any('读者年龄' in s for s in issues),blocked)

    def test_direct_answers_and_short_copy(self):
        title = '商场停车费下月调整，首小时仍免费'
        for mode in ('long', 'flash'):
            def issues(body):
                return check_draft_quality(mode=mode, track='hot', title=title, body=body)
            self.assertEqual(issues('商场公告写明，下月起停车第一小时免费。超过一小时，每小时收费从两元调到三元。停两小时，多付一元。'), [])
            for body in ('', '   ', '。。。', title):
                self.assertTrue(issues(body))

    def test_hooks_and_peer_ranking_are_advisory(self):
        import json
        with patch.object(desk.subprocess, 'run') as run:
            for passed in (True, False):
                run.return_value.stdout = json.dumps({
                    'pass': passed, 'beat_peers': False, 'hook_ok': False,
                    'best_index': 0, 'keywords': ['商场', '停车费']})
                ok, _, _ = desk.blind_title_check('商场停车费下月调整，首小时仍免费',
                                                  'long', peer_titles=['同行标题'])
                self.assertIs(ok, passed)
