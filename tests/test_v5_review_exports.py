"""Synthetic source changes only. No real review decisions or credentials."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import zipfile

from PIL import Image, ImageDraw

from v3 import export_adaptive_reviewed, export_reviewed, export_reviewed_regions
from v3.review_binding import binding


class ReviewedExports(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.temp / "input"
        self.source.mkdir()
        self.original = self.source / "example.png"
        image = Image.new("RGB", (300, 400), "white")
        draw = ImageDraw.Draw(image)
        for y in (20, 250):
            draw.text((14, y), "SYNTHETIC TEXT ONLY 12345", fill="black")
            draw.text((14, y + 30), "SYNTHETIC EXAMPLE", fill="black")
        image.save(self.original)
        self.hash = hashlib.sha256(self.original.read_bytes()).hexdigest()
        self.output = self.temp / "out.zip"

        def area(top, bottom, label):
            px = [0, top, 300, bottom]
            image.crop(px).save(self.temp / label)
            return dict(page=1, source=self.original.name, box=[0, top / 400, 1, bottom / 400],
                        originalPixelBox=px, reviewCrop=label, sourceSha256=self.hash)
        self.item = dict(page=1, number=2, answer=1,
                         question_regions=[area(0, 200, "q.png")],
                         solution_regions=[area(200, 400, "s.png")],
                         answer_region=[dict(area(300, 400, "a.png"), value=1)])
        self.review = dict(page=1, number=2, printed_answer=1, subject="TEST ONLY", exam="2025 round 1",
                           status="REVIEWED_PASS", full_crop_validation="completed", reviewer="fixture")

    def data(self, name, value):
        p = self.temp / name
        p.write_text(json.dumps(value), encoding="utf8")
        return p

    def regions(self, question=None, decision=None, season=1):
        owner = self.data("owner.json", {"questions": [question or self.item]})
        reviews = self.data("review.json", {"items": [decision or self.review]})
        return export_reviewed_regions.export(self.source, owner, reviews, self.output, 2025, exam_round=season)

    def reject(self, callback, *args):
        with self.assertRaises(ValueError):
            callback(*args)
        self.assertFalse(self.output.exists())

    def test_bound_fields_cannot_downgrade_to_legacy(self):
        self.reject(self.regions, dict(self.item, continuationWarnings=[{"code": "question-cut"}]))
        self.reject(self.regions, dict(self.item, continuationWarnings=[]))
        self.reject(self.regions, self.item, dict(self.review, extractionReview={"fingerprint": "bad"}))

    def test_invalid_legacy_values(self):
        self.reject(self.regions, self.item, dict(self.review, subject="  "))
        for number in (0, 5, True):
            q = dict(self.item, answer=number)
            self.reject(self.regions, q, dict(self.review, printed_answer=number))
        self.reject(self.regions, self.item, dict(self.review, exam="2025 round 1-2 combined"), "1")
        self.reject(self.regions, self.item, dict(self.review, exam="2025 round 1-2 combined"), 1)
        self.reject(self.regions, self.item, dict(self.review, exam="20250 round 1"))
        self.reject(self.regions, self.item, dict(self.review, exam="2025 round 10"), "1")

    def test_overlap_or_invalid_order(self):
        self.reject(self.regions, dict(self.item, solution_regions=self.item["question_regions"]))
        q = copy.deepcopy(self.item)
        q["question_regions"][0]["order"] = 2
        self.reject(self.regions, q)

    def test_bound_source_changed_before_cropping(self):
        with Image.open(self.original) as im:
            im.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(self.original)
        self.reject(self.regions)

    def test_blank_source_even_with_matching_hash(self):
        Image.new("RGB", (300, 400), "white").save(self.original)
        for regions in ("answer_region", "question_regions", "solution_regions"):
            self.item[regions][0]["sourceSha256"] = hashlib.sha256(self.original.read_bytes()).hexdigest()
        self.reject(self.regions)

    def test_metadata_in_new_fingerprint(self):
        q = dict(self.item, subject="TEST", year=2025, exam_round=1)
        first = binding(self.source, q)["fingerprint"]
        for changes in [dict(subject="OTHER"), dict(year=2024), dict(exam_round=2)]:
            self.assertNotEqual(first, binding(self.source, dict(q, **changes))["fingerprint"])

    def test_correct_legacy_metadata_and_source(self):
        self.regions()
        with zipfile.ZipFile(self.output) as z:
            meta = z.read("bank.json")
            self.assertEqual(z.read("bank.sha256").decode(), hashlib.sha256(meta).hexdigest())
            q = json.loads(meta)["questions"][0]
            self.assertEqual(q["provenance"]["reviewer"], "fixture")
            self.assertEqual([a["order"] for a in q["provenance"]["areas"]], [0, 0])
            self.assertFalse(q["provenance"]["automaticApproval"])
            self.assertTrue(all(z.getinfo(p).compress_type == 0 for p in z.namelist()))

    def test_adaptive_requires_verified_source(self):
        q = dict(page=1, number=2, answer=1, source=self.original.name,
                 answerEvidence={"reason": "single-candidate-not-verified"},
                 questionBox=[0, 0, 1, .5], solutionBox=[0, .5, 1, 1])
        d = dict(review="REVIEWED_PASS", autoApproved=False, year=2022, round="2회",
                 reviewer="fixture", items=[dict(page=1, number=2, answer=1, subject="TEST")])

        def run(item, decision):
            return export_adaptive_reviewed.export(self.source, self.data("adaptive.json", {"questions": [item]}),
                                                    self.data("decision.json", decision), self.output)
        self.reject(run, q, d)
        self.reject(run, dict(q, sourceSha256="0" * 64), d)
        good = dict(q, sourceSha256=self.hash)
        self.reject(run, good, dict(d, items=[]))
        self.reject(run, good, dict(d, items=[dict(d["items"][0], subject="")]))
        run(good, d)
        with zipfile.ZipFile(self.output) as z:
            provenance = json.loads(z.read("bank.json"))["questions"][0]["provenance"]
            self.assertEqual([a["order"] for a in provenance["areas"]], [0, 0])

    def test_original_crop_requires_current_evidence(self):
        d = dict(finalStatus="REVIEWED_PASS", autoApproved=False, year=2022, round="2회",
                 originalNeedsFix=[], reviewer="fixture", answers=[dict(page=1, number=2, answer=1)])
        def run(item):
            self.data("ownership.json", dict(questionTopPadding=.012, answerBottomPadding=.002,
                                             questions=[item]))
            return export_reviewed.export(self.source, self.temp, self.data("d.json", d), self.output)
        bad = copy.deepcopy(self.item)
        bad["question_regions"][0]["sourceSha256"] = "0" * 64
        self.reject(run, bad)
        run(self.item)
        with zipfile.ZipFile(self.output) as z:
            q = json.loads(z.read("bank.json"))["questions"][0]
            self.assertEqual(q["provenance"]["reviewer"], "fixture")
            self.assertEqual([a["order"] for a in q["provenance"]["areas"]], [0, 0])

    def test_replaced_during_packaging_leaves_no_output(self):
        from unittest.mock import patch
        original = zipfile.ZipFile.writestr
        def replace_during_write(archive, filename, *args, **kwargs):
            if filename == "bank.json":
                Image.new("RGB", (300, 400), "blue").save(self.original)
            return original(archive, filename, *args, **kwargs)
        with patch.object(zipfile.ZipFile, "writestr", replace_during_write):
            self.reject(self.regions)
        self.assertFalse(list(self.temp.glob(".review-*")))

    def test_new_review_is_bound_to_exam_and_named_reviewer(self):
        meta = dict(year=2025, round="1", subject=self.review["subject"])
        q = dict(self.item, answerAudit={"acceptedValue": 1})
        sign = binding(self.source, q, metadata=meta)
        review = dict(exam=meta, fingerprint=sign["fingerprint"], printedAnswer=1,
                      sourceCompared=True, boundariesChecked=True,
                      answerOwnershipChecked=True, reviewer="verified-tester", resolutions=[])
        decision = dict(self.review, extractionReview=review)
        self.reject(self.regions, q, dict(decision, subject="unrelated"))
        self.reject(self.regions, q, dict(decision, extractionReview=dict(review, reviewer=" ")))
        self.reject(self.regions, q, dict(decision, exam="2025 round 2"), 2)
        self.regions(q, decision)
        with zipfile.ZipFile(self.output) as z:
            exported = json.loads(z.read("bank.json"))["questions"][0]
            self.assertEqual(exported["provenance"]["reviewer"], "verified-tester")
            self.assertEqual(exported["sourceReviewAudit"]["exam"], meta)

    def test_answer_page_or_box_conflicts_and_review_downgrade(self):
        for extra in ({"page": 2}, {"box": [-1, 0, 1, 1]}, {"sourceSha256": "0" * 64}):
            q = copy.deepcopy(self.item)
            q["answer_region"][0].update(extra)
            self.reject(self.regions, q)
        self.reject(self.regions, self.item, dict(self.review, automaticApproval=True))
        self.reject(self.regions, self.item, dict(self.review, reviewer=""))
        self.reject(self.regions, self.item, dict(self.review, reviewPolicy="source-bound-v1"))
        self.reject(self.regions, dict(self.item, page=2), dict(self.review, page=2))
        self.reject(self.regions, self.item, dict(self.review, sourceHashes={self.original.name: "0" * 64}))
        self.reject(self.regions, self.item, dict(self.review, full_crop_validation=None))

    def test_existing_output_may_not_be_replaced(self):
        self.output.write_bytes(b"existing")
        with self.assertRaises(ValueError):
            self.regions()
        self.assertEqual(self.output.read_bytes(), b"existing")
