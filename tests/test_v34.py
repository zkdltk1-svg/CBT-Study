import copy
import unittest
from v3.screen_a import check_observations,screen


class InjectedErrors(unittest.TestCase):
    def setUp(self):
        self.source=dict(choices=[dict(page=1,box=[.1,.2+i*.1,.2,.25+i*.1],value=i+1) for i in range(4)],
          diagrams=[dict(page=1,box=[.25,.2,.45,.4])],numberMarkers=[dict(page=1,number=1,box=[.05,.12,.09,.15]),dict(page=1,number=2,box=[.05,.8,.09,.83])],
          answerMarks=[dict(id='a',owner=1,value=2,page=1,box=[.4,.68,.45,.70]),
                       dict(id='b',owner=2,value=3,page=1,box=[.4,.9,.45,.92])],
          solutionFragments=[dict(id='s1',page=1,box=[0,.65,.5,.75],order=0),
                             dict(id='s2',page=2,box=[0,.1,.5,.3],order=1)])
        self.good=dict(number=1,question=[dict(page=1,box=[0,.1,.5,.6])],
             solutions=[dict(id='s1',page=1,box=[0,.65,.5,.75]),dict(id='s2',page=2,box=[0,.1,.5,.3])],answerId='a',answer=2)

    def test_control(self):self.assertEqual(check_observations(self.good,self.source),[])
    def test_choice_bottom_cut(self):
        c=copy.deepcopy(self.good);c['question'][0]['box'][3]=.49
        self.assertIn('choices-clipped',check_observations(c,self.source))
    def test_diagram_cut(self):
        c=copy.deepcopy(self.good);c['question'][0]['box'][2]=.35
        self.assertIn('diagrams-clipped',check_observations(c,self.source))
    def test_next_question_included(self):
        c=copy.deepcopy(self.good);c['question'][0]['box'][3]=.84
        self.assertIn('next-question-included',check_observations(c,self.source))
    def test_answer_exposed(self):
        c=copy.deepcopy(self.good);c['question'][0]['box'][3]=.71
        self.assertIn('answer-exposed',check_observations(c,self.source))
    def test_wrong_owner(self):
        c=copy.deepcopy(self.good);c['answerId']='b';c['answer']=3
        self.assertIn('answer-ownership-or-value',check_observations(c,self.source))
    def test_missing_solution(self):
        c=copy.deepcopy(self.good);c['solutions'].pop()
        self.assertIn('solution-fragments-missing-or-extra',check_observations(c,self.source))
    def test_wrong_order(self):
        c=copy.deepcopy(self.good);c['solutions'].reverse()
        self.assertIn('solution-order',check_observations(c,self.source))

    def test_full_image_does_not_require_four_separate_choice_images(self):
        item=dict(page=1,number=1,question_regions=[{'page':1}],solution_regions=[{'kind':'explanation'}],
                  answer_region=[{'page':1}],answer=2,source_pages=[1],issues=['four-choice-glyphs-unconfirmed'])
        result=screen([item]);self.assertEqual(result['items'][0]['category'],'A-candidate')
        self.assertEqual(result['items'][0]['status'],'REVIEW')


if __name__=='__main__':unittest.main()
