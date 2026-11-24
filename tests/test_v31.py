import unittest
import cv2
import numpy as np
from v3.visual import ContinuationTracker, sequence_findings, template_hits


class VisualSafetyTest(unittest.TestCase):
    def test_sequence_gap_does_not_invent_question(self):
        numbers=[dict(number=8),dict(number=10)]
        findings=sequence_findings(numbers)
        self.assertEqual(findings[0]['missing'],[9])
        self.assertEqual(len(numbers),2)

    def test_continuation_is_review_not_an_automatic_link(self):
        tracker=ContinuationTracker()
        item=dict(number=1,explanationCandidate=None,answerCandidates=[])
        self.assertEqual(tracker.advance(1,[item]),[])
        events=tracker.advance(2,[])
        self.assertEqual(events[0]['type'],'continuation-unresolved')
        self.assertEqual(events[0]['state'],'REVIEW_REQUIRED')

    def test_multiscale_matching_deduplicates_hits(self):
        template=np.zeros((16,16),dtype=np.uint8)
        cv2.line(template,(3,3),(12,12),255,2)
        page=np.zeros((60,60),dtype=np.uint8);page[20:36,30:46]=template
        hits=template_hits(page,template,.99)
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]['box'][:2],[30,20])


if __name__=='__main__': unittest.main()
