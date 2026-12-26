from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.desk_review import review

class ReconciliationTests(unittest.TestCase):
    def test_pending_or_unmapped_is_not_a_zero(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'observations').mkdir()
            (root/'2026-12.csv').write_text(
                'published_to_toutiao,toutiao_content_id,published_at,mode,review_notes\n'
                'yes,a,2026-12-31T11:00+08:00,long,审核中 引用AI已勾\n'
                ',b,,long,审核中：已提交\n'
                'yes,c,2026-12-31,long,\n'
                'yes,,2026-12-31,long,\n'
                'yes,d,2026-12-31T11:00+08:00,long,已发布\n')
            (root/'observations/2027-01-01.csv').write_text(
                'toutiao_content_id,measured_at,impressions,reads\n'
                'a,2027-01-01T11:20+08:00,20,9\n'
                'x,2027-01-01T11:21+08:00,40,8\n'
                'x,2027-01-01T11:41+08:00,46,9\n'
                'c,2027-01-01T11:41+08:00,20,2\n'
                'd,2027-01-01T11:20+08:00,15,0\n')
            r = review(root)
            self.assertEqual(r['待核审核状态'], 2)
            self.assertEqual(r['标记发布'], 3)
            self.assertEqual(r['缺作品ID'], 1)
            self.assertEqual(r['观测作品数'], 4)
            self.assertEqual(r['未匹配观测作品数'], 2)
            self.assertEqual(r['已匹配但时间或ID待核'], 1)
            g = r['24小时_按北京发布日期与体裁'][0]['汇总']
            self.assertEqual((g['篇数'], g['零阅读']), (1, 1))
