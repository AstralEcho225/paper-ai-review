"""Offline regression checks using fictional input."""
import unittest
from compare_runs import align, summary
from review_series import timeline


def sample(lines, key, score, count, total):
    return dict(paragraphs=dict(enumerate(lines,1)), layout=['Normal']*len(lines),
                score=score, total=total, flagged=count, regions=[], time='2020-01-0'+key,
                docHash='d'+key, reportSha256='r'+key, equationHash='e', unlocatedRuns={},
                colourMatches={'red':{2:dict(matched=4,pages=[2],anchor='示例')}})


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
