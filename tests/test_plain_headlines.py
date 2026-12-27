import unittest

from src.quality_gate import check_draft_quality, headline_shorthand


class PlainHeadlines(unittest.TestCase):
    def test_block(self):
        for title in ['娃哈哈谈补偿0.6N，工人怎么选', '补偿０．６ ｎ的方案', 'N＋1怎么算', '京东采 销只占4.6%', '补偿2N']:
            self.assertTrue(headline_shorthand(title))
            self.assertTrue(any('岗位简称' in msg for msg in check_draft_quality(
                mode='long', track='hot', title=title, body='')))

    def test_allow(self):
        for title in ['京东年终奖，哪些人能拿到', '补偿方案有没有写清工资', '京东采购和销售人员', '5G与AI', '10nm芯片', '手机支持5GHz和NFC']:
            self.assertFalse(headline_shorthand(title))
