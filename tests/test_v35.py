"""Regression using the already processed, local source-derived pages."""
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]


@unittest.skipUnless((ROOT/'private/v3/v35-corrected-352-366/ownership.json').exists() and
                     (ROOT/'private/v3/v35-independent-391-394/ownership.json').exists(),
                     'private source-derived fixtures unavailable')
class RealImageRegression(unittest.TestCase):
    def test_q6_padding_does_not_include_prior_printed_answer(self):
        result=json.loads((ROOT/'private/v3/v35-corrected-352-366/ownership.json').read_text(encoding='utf8'))
        links=json.loads((ROOT/'private/v3/v33-continuations-352-390.json').read_text(encoding='utf8'))['links']
        q=next(q for q in result['questions'] if q['page']==352 and q['number']==6)
        previous=next(a for a in links if a['fromPage']==352 and a['fromNumber']==5)
        self.assertLess(previous['answerCandidate']['box'][3],q['question_regions'][0]['box'][1])
        self.assertEqual(q['validation_status'],'REVIEW')

    def test_next_marker_does_not_enter_q6_explanation(self):
        result=json.loads((ROOT/'private/v3/v35-corrected-352-366/ownership.json').read_text(encoding='utf8'))
        q=next(q for q in result['questions'] if q['page']==352 and q['number']==6)
        qnext=next(q for q in result['questions'] if q['page']==352 and q['number']==7)
        self.assertLess(q['solution_regions'][0]['box'][3],qnext['question_regions'][0]['box'][1])

    def test_unseen_duplicate_answer_remains_review(self):
        result=json.loads((ROOT/'private/v3/v35-independent-391-394/ownership.json').read_text(encoding='utf8'))
        q=next(q for q in result['questions'] if q['page']==394 and q['number']==44)
        self.assertGreater(len(q['answer_region']),1)
        self.assertIn('answer-glyph-ambiguous',q['issues'])
        self.assertEqual(q['validation_status'],'REVIEW')


if __name__=='__main__':unittest.main()
