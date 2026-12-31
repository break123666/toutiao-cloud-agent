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

    def test_reader_age(self):
        for title,blocked in [('５０ 岁的人看苏宁',True),('五十岁看苏宁',True),
                              ('苏宁花了50亿元吗',False),('150岁的老字号',False)]:
            issues=check_draft_quality(mode='long',track='hot',title=title,body='')
            self.assertEqual(any('读者年龄' in s for s in issues),blocked)
