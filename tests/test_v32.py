import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from v3.compare_numbers import compare
from v3.continuations import associate_slots
from v3.visual import retry_gaps
from v3.sample_bank import build


def item(n,answers=None):
    return dict(number=n,answerCandidates=answers or [])


def slot(page,col,questions=(),answers=()):
    return dict(page=page,col=col,questions=list(questions),
                leading=dict(area=[0,.08,.5,.3],answers=list(answers)))


class RegressionTests(unittest.TestCase):
    def test_same_page_column_continuation_stays_unverified(self):
        evidence=dict(value=2,score=.9,margin=.1)
        links,errors=associate_slots([slot(1,0,[item(5)]),slot(1,1,[item(6,[evidence])],[evidence])])
        self.assertEqual((links[0]['fromNumber'],links[0]['toColumn']),(5,1))
        self.assertEqual(links[0]['status'],'review')

    def test_unresolved_can_span_blank_page(self):
        evidence=dict(value=2,score=.9,margin=.1)
        links,_=associate_slots([slot(1,1,[item(5)]),slot(2,0),slot(2,1,answers=[evidence])])
        self.assertEqual((links[0]['fromPage'],links[0]['toPage']),(1,2))

    def test_unknown_layout_does_not_link_across_page(self):
        evidence=dict(value=2,score=.9,margin=.1)
        links,errors=associate_slots([slot(1,1,[item(5)]),slot(2,None),slot(3,0,answers=[evidence])])
        self.assertFalse(links)
        self.assertEqual(errors['continuation-blocked-by-layout'],1)

    def test_conflicting_leading_markers_do_not_link(self):
        links,errors=associate_slots([slot(1,0,[item(5)]),slot(1,1,answers=[{'value':1},{'value':2}])])
        self.assertFalse(links);self.assertEqual(errors['ambiguous-leading-answers'],1)

    def test_duplicate_numbers_count_as_false_positives(self):
        ref={'questions':[{'page':1,'number':1}]}
        results={'pages':[{'index':1,'numbers':[{'number':1},{'number':1}]}]}
        comparison=compare(ref,results)
        self.assertEqual((comparison['matches'],comparison['falsePositive']),(1,1))

    def test_gap_retry_does_not_invent_glyphs(self):
        numbers=[dict(number=8,col=0,box=[0,.1,.1,.2]),dict(number=10,col=0,box=[0,.4,.1,.5])]
        with patch('v3.visual.detect_numbers',return_value=[]):
            self.assertEqual(retry_gaps(None,None,numbers),numbers)

    def test_unreviewed_candidate_cannot_be_packaged_as_sample(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);reference=root/'reference.json'
            reference.write_text(json.dumps({'questions':[{'status':'review','provenance':{}}]}),encoding='utf8')
            with self.assertRaises(ValueError): build(reference,root/'bank.zip')
            self.assertFalse((root/'bank.zip').exists())


if __name__=='__main__': unittest.main()
