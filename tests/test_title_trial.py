import unittest
from src.title_trial import assignment, guidance, verified_pair, describe

class Trial(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(assignment('2026-12-27','0900'),'金额')
        self.assertEqual(assignment('2026-12-28','0900'),'无金额')
        self.assertEqual(assignment('2027-01-02','2000'),'无金额')
        self.assertFalse(guidance('2027-01-03','0900'))
        self.assertFalse(guidance('2026-12-27','1200'))

    def test_title_guard(self):
        draft=dict(title='花了三年，还要追加20亿元',alts=['花了三年，为何还要追加投资'])
        bucket=verified_pair('2026-12-27','0900',draft)
        self.assertEqual(bucket,'金额轮换-金额')
        row=dict(**draft,strategy_bucket=bucket,published_title=draft['title'],reads='21',impressions='2,000')
        self.assertIn('10.5',describe([row]))
        self.assertFalse(describe([dict(row,published_title='改过'),dict(row,impressions='0')]))
        self.assertEqual(verified_pair('2026-12-27','0900',dict(draft,alts=[])),'curated')
