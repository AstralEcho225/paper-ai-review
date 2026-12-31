"""Offline regression checks using fictional input."""
import unittest
from compare_runs import align, summary
from review_series import timeline
from ai_target import evaluate


def sample(lines, key, score, count, total):
    return dict(paragraphs=dict(enumerate(lines,1)), layout=['Normal']*len(lines),
                score=score, total=total, flagged=count, regions=[], time='2020-01-0'+key,
                docHash='d'+key, reportSha256='r'+key, equationHash='e', unlocatedRuns={},
                colourMatches={'red':{2:dict(matched=4,pages=[2],anchor='示例')}})


class TargetTests(unittest.TestCase):
    def setUp(self):
        self.sha = 'a' * 64
        self.scope = ['qianbi', 'paperpass', 'speedai-zhiwang']
        self.q = dict(platform='千笔模拟知网', stage='report_saved', score=2, sha256=self.sha)
        self.p = dict(platform='PaperPass 免费版', stage='result', aigc=4, similarity=80, sha256=self.sha)
        self.s = dict(site='SpeedAI', source='imported_report', mode='模拟知网',
                      free=True, percent='5.00', sha256=self.sha)

    def check(self, *rows):
        return evaluate(self.sha, self.scope, rows, 5)

    def test_inclusive_and_highest(self):
        out = self.check(self.p, self.s, self.q)
        self.assertEqual((out['status'], out['sources']), ('达标', ['speedai-zhiwang']))
        for high in ('5.01', '5.0001'):
            self.assertEqual(self.check(self.q, dict(self.p, aigc=high), self.s)['status'], '未达标')
        self.assertEqual(self.check(self.q, self.p, self.s, dict(self.q, score=8))['status'], '未达标')
        self.assertEqual(self.check(self.q, self.p, dict(self.s, percent=4))['sources'], self.scope[1:])

    def test_incomplete(self):
        self.assertEqual(self.check()['status'], '待核验')
        self.assertEqual(self.check(self.q, self.p)['missing'], self.scope[2:])
        self.assertEqual(self.check(self.q, self.s)['status'], '待核验')
        self.assertEqual(self.check(dict(self.q, score=6))['status'], '未达标')

    def test_reject_bad_evidence(self):
        for row in [dict(self.p, aigc=None), dict(self.p, stage='conflict'),
                    dict(self.q, sha256='b'*64), dict(self.s, mode='模拟维普'),
                    dict(self.s, percent='NaN'), dict(self.q, score=101)]:
            with self.assertRaises(ValueError):
                self.check(row)

    def test_user_target(self):
        for limit, strict in [(4.9, False), (5, True), (101, False)]:
            with self.assertRaises(ValueError):
                evaluate(self.sha, self.scope, [], limit, strict)
        for strict, status in [(True, '未达标'), (False, '达标')]:
            out = evaluate(self.sha, ['qianbi'], [dict(self.q, score=10)], 10, strict)
            self.assertEqual(out['status'], status)
        self.assertEqual(evaluate(self.sha, ['qianbi'], [dict(self.q, score=0)], 5)['status'], '达标')


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.a=sample(['引言','原句','参考文献','甲'],'1',20,20,100)
        self.b=sample(['引言','改写','参考文献','甲','乙'],'2',15,30,200)
        self.c=sample(['引言','定稿','参考文献','甲','乙'],'3',10,15,150)

    def test_local_anchors(self):
        self.assertEqual(align(self.a,self.b)[2],(2,'前后段匹配候选'))
        self.b['layout'][1]='Heading 1'
        self.assertNotIn(2,align(self.a,self.b))

    def test_splits_and_duplicates(self):
        for lines in [['引言','前半','后半','参考文献','甲'],['引言','乙','参考文献','甲','乙']]:
            self.assertNotIn(2,align(self.a,sample(lines,'2',10,10,100)))

    def test_bounds(self):
        self.assertIn('未达到',timeline([self.a,self.b],15))
        self.assertIn('当前稿达到',timeline([self.a,self.b,self.c],15))
        self.assertNotIn('目标',timeline([self.a,self.b]))
        self.assertIn('分母',timeline([self.a,self.b]))
        self.assertEqual(summary(self.b,self.c,15)['deltaFlagged'],-15)

    def test_order(self):
        for runs in [[self.a],[self.a,self.a],[self.b,self.a],[self.a,dict(self.b,reportSha256='r1')]]:
            with self.assertRaises(ValueError):
                timeline(runs)

    def test_formula(self):
        self.b['paragraphs'][2]='SI＝A/B'
        self.assertTrue(summary(self.a,self.b,15)['review'][0]['keep'])


if __name__=='__main__':
    unittest.main()
