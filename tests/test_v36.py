import json
from pathlib import Path
import unittest
from v3.adaptive_boundary import ending


class AdaptiveSafety(unittest.TestCase):
    def test_overlapping_equal_candidates_are_recorded_as_duplicates(self):
        a=dict(box=[.1,.3,.14,.34],page=1,value=1,score=.9)
        b=dict(box=[.101,.301,.141,.341],page=1,value=1,score=.85)
        mark,evidence=ending(dict(answer_region=[a,b]),None)
        self.assertIsNotNone(mark);self.assertEqual(len(evidence['duplicates']),1)

    def test_overlapping_disagreeing_values_stay_ambiguous(self):
        a=dict(box=[.1,.3,.14,.34],page=1,value=1,score=.9)
        b=dict(box=[.101,.301,.141,.341],page=1,value=2,score=.85)
        mark,evidence=ending(dict(answer_region=[a,b]),None)
        self.assertIsNone(mark);self.assertEqual(len(evidence['accepted']),2)

    def test_distinct_plausible_answers_are_not_silently_merged(self):
        a=lambda y,v:dict(box=[.5,y,.52,y+.01],page=1,value=v,score=.9)
        mark,evidence=ending(dict(answer_region=[a(.3,1),a(.5,2)]),None)
        self.assertIsNone(mark)
        self.assertEqual(evidence['reason'],'ambiguous-answer-markers')
        self.assertEqual(len(evidence['accepted']),2)

    def test_weak_candidate_is_not_discarded_without_next_number(self):
        a=dict(box=[.1,.3,.12,.31],page=1,value=1,score=.2)
        b=dict(box=[.4,.4,.42,.41],page=1,value=2,score=.9)
        mark,evidence=ending(dict(answer_region=[a,b]),None)
        self.assertIsNone(mark);self.assertEqual(len(evidence['accepted']),2)


ROOT=Path(__file__).resolve().parents[1]
@unittest.skipUnless((ROOT/'private/v3/v36-adaptive-391-394/adaptive.json').exists(),'private fixture unavailable')
class ActualPageRegression(unittest.TestCase):
    def test_observed_394_q44_star_false_candidate_is_preserved_as_rejection(self):
        data=json.loads((ROOT/'private/v3/v36-adaptive-391-394/adaptive.json').read_text(encoding='utf8'))
        q=next(q for q in data['questions'] if q['page']==394 and q['number']==44)
        self.assertEqual(q['status'],'REVIEW')
        self.assertEqual(q['answerEvidence']['rejected'][0]['reason'],'weak-glyph-in-next-number-star-zone')
        self.assertLess(q['solutionBox'][3],q['answerEvidence']['rejected'][0]['candidate']['box'][1])


if __name__=='__main__':unittest.main()
