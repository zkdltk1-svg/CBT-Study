import unittest
from unittest.mock import patch
from v3.ownership import assemble,fragment
from v3.continuations import associate_slots


def region():
    return dict(number=9,col=0,numberBox=[.1,.1,.2,.12],questionCandidate=[0,.1,.5,.3],
        explanationCandidate=[0,.3,.5,.9],explanationMarkerScore=.9,
        answerCandidates=[dict(labelBox=[.4,.6,.42,.62],value=2,score=.95,margin=.2)],reasons=[])


class OwnershipSafety(unittest.TestCase):
    @patch('v3.ownership.choices',return_value=[])
    def test_answer_limits_explanation_but_not_auto_approval(self,_):
        p=dict(index=1,file='page.jpg',regions=[region()],sequenceFindings=[])
        result,_=assemble(p,None,None,{})
        self.assertAlmostEqual(result[0]['solution_regions'][0]['box'][3],.626)
        self.assertEqual(result[0]['validation_status'],'REVIEW')
        self.assertIn('ownership-unverified',result[0]['issues'])

    @patch('v3.ownership.choices',return_value=[])
    def test_gap_marks_possible_contamination(self,_):
        p=dict(index=1,file='page.jpg',regions=[region()],
               sequenceFindings=[dict(type='possible-gap',between=[9,11])])
        result,_=assemble(p,None,None,{})
        self.assertIn('missing-number-may-contaminate',result[0]['issues'])

    @patch('v3.ownership.choices',return_value=[])
    def test_continuation_attaches_candidate_and_stays_review(self,_):
        q=region();q['answerCandidates']=[]
        p=dict(index=1,file='page.jpg',regions=[q],sequenceFindings=[])
        a=dict(box=[.8,.4,.82,.42],value=4,score=.95,margin=.2)
        link=dict(toPage=2,toFile='next.jpg',area=[0,.1,1,.9],answerCandidate=a)
        result,_=assemble(p,None,None,{(1,0,9):[link]})
        self.assertEqual(result[0]['source_pages'],[1,2])
        self.assertAlmostEqual(result[0]['solution_regions'][-1]['box'][3],.426)
        self.assertEqual(result[0]['answer_region'][0]['ownership'],'unverified')

    def test_fullpage_continuation_remains_review(self):
        item=dict(number=46,answerCandidates=[])
        answer=dict(value=4,score=.9,margin=.2)
        slots=[dict(page=1,col=1,leading=dict(area=[0,0,1,.1],answers=[]),questions=[item]),
               dict(page=2,col='full',leading=dict(area=[0,.1,1,.9],answers=[answer]),questions=[])]
        links,_=associate_slots(slots)
        self.assertEqual((links[0]['fromNumber'],links[0]['toColumn'],links[0]['status']),(46,'full','review'))

    def test_invalid_box_is_rejected(self):
        with self.assertRaises(ValueError): fragment(1,'a.jpg',[0,.8,1,.1],'question','x')


if __name__=='__main__':unittest.main()
