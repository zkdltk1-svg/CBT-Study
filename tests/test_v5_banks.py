import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from PIL import Image

from recovery import banks


IMAGE = "images/question.png"
ALIAS = "소방전기시설의구조및원리"


def png_bytes():
    with io.BytesIO() as output:
        Image.new("RGB", (4, 4), "white").save(output, "PNG")
        return output.getvalue()


def question(item_id="question-id", **changes):
    row = dict(id=item_id, rev=1, type="choice", status="ready", year=2021, round=4,
               certificate="소방설비기사(전기)", subject=banks.FIRE_SUBJECT, number=66,
               options=[1, 2], answer=dict(kind="single", ids=[1], page=1),
               images=[IMAGE], explanations=[])
    row.update(changes)
    return row


def bank_bytes(rows, *, png=None, hashes=None, checksum=None, compression=zipfile.ZIP_STORED,
               duplicate=False, version=1):
    data = png_bytes() if png is None else png
    manifest = dict(format=1, id="bank-id", version=version, questions=rows,
                    hashes={IMAGE: banks.sha256(data)} if hashes is None else hashes)
    meta = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression) as archive:
        archive.writestr("bank.json", meta)
        archive.writestr("bank.sha256", checksum or banks.sha256(meta))
        archive.writestr(IMAGE, data)
        if duplicate:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr(IMAGE, data)
    return output.getvalue()


class BankAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.delivery = self.root / "배포"
        self.delivery.mkdir()

    def write(self, name, content):
        path = self.delivery / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def run_cli(self, report):
        script = Path(banks.__file__).resolve()
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(script), "--delivery", str(self.delivery),
             "--report", str(report)], capture_output=True, encoding="utf-8", check=False,
        )

    def test_cli_matches_nested_bank_and_preserves_inputs(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("문제은행/통합.ZIP", bank_bytes([
                question("merged-question-id", year="２０２１년", round="제4회 (2021-09-12)", subject=ALIAS),
            ]))
        per_round = bank_bytes([question()])
        direct_path = self.write("회차/개별.zip", per_round)
        with zipfile.ZipFile(self.delivery / "전달.zip", "w") as outer:
            outer.writestr("안내.txt", "합성 fixture")
            outer.writestr("내부.zip", inner.getvalue())
        before = (self.delivery / "전달.zip").read_bytes()
        output = self.root / "검사.json"

        result = self.run_cli(output)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("은행 2개", result.stdout)
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertTrue(report["private"])
        self.assertFalse(report["automatic_approval"])
        self.assertEqual(report["summary"], dict(documents=2, bundles=2, question_rows=2, pngs=2,
                                                failures=0, matches=1, holds=0))
        group, = report["cross_package_groups"]
        self.assertEqual(group["evidence"], "prefixed_id_suffix")
        self.assertEqual(group["key"]["subject"], banks.FIRE_SUBJECT)
        self.assertIn(ALIAS, [member["subject"] for member in group["members"]])
        self.assertIn(["전달.zip", "내부.zip", "문제은행/통합.ZIP"],
                      [member["archive"] for member in group["members"]])
        self.assertNotIn(str(self.root), output.read_text(encoding="utf-8"))
        self.assertEqual(direct_path.read_bytes(), per_round)
        self.assertEqual((self.delivery / "전달.zip").read_bytes(), before)
        self.assertEqual(self.run_cli(output).returncode, 2)
        self.assertEqual(self.run_cli(direct_path).returncode, 2)

    def test_sample_has_no_exam_year_but_is_still_a_validated_bank(self):
        sample = Path(banks.__file__).resolve().parents[1] / 'app/sample.zip'
        self.write('sample.zip', sample.read_bytes())
        result = banks.audit_delivery(self.delivery)
        self.assertEqual(result["summary"]["failures"], 0)
        self.assertTrue(result["archives"][0]["sample"])
        self.assertFalse(result["cross_package_groups"])
        self.write('other.zip', bank_bytes([question(year="예제")]))
        self.assertGreater(banks.audit_delivery(self.delivery)["summary"]["failures"], 0)

    def test_alias_is_limited_to_specified_sitting_and_questions(self):
        for change in (dict(number=65), dict(number=81), dict(year=2022), dict(round=2),
                       dict(certificate="다른 자격증"), dict(track="실기")):
            with self.subTest(change=change):
                left = banks.comparison_key(question(**change), {})
                right = banks.comparison_key(question(subject=ALIAS, **change), {})
                self.assertNotEqual(left, right)
        self.assertEqual(banks.normalize_round("제1·2회 통합"),
                         banks.normalize_round("1-2 combined"))
        self.assertNotEqual(banks.normalize_round("1-2 combined"), banks.normalize_round("1회"))
        self.assertEqual(banks.comparison_key(question(type="written", subject="실기"), {})[1], "실기")

    def test_records_ambiguity_answer_conflict_and_exact_match(self):
        self.write("left.zip", bank_bytes([
            question("match", number=67), question("same-key", number=68),
            question("answer", number=69), question("slot", number=70),
            question("slot-other", number=70), question("misplaced", number=71),
        ]))
        self.write("right.zip", bank_bytes([
            question("match", number=67), question("largersame-key", number=68),
            question("answer", number=69, answer=dict(kind="single", ids=[2], page=5)),
            question("slot", number=70), question("misplaced", number=72),
        ]))
        output = self.root / "보고서.json"
        result = self.run_cli(output)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(output.read_text(encoding="utf-8"))
        groups = {group["key"]["number"]: group for group in report["cross_package_groups"]}
        self.assertEqual(groups["67"]["evidence"], "identical_id")
        for number, reason in {"68": "insufficient_id_evidence", "69": "conflicting_answers",
                               "70": "multiple_rows_in_package",
                               "71": "id_used_for_different_question_keys",
                               "72": "id_used_for_different_question_keys"}.items():
            self.assertEqual(groups[number]["status"], "hold")
            self.assertIn(reason, groups[number]["reasons"])

    def test_corrupt_banks_are_reported_and_scan_continues(self):
        self.write("broken.zip", b"not a zip")
        self.write("compressed.zip", bank_bytes([question()], compression=zipfile.ZIP_DEFLATED))
        self.write("bad-fields.zip", bank_bytes([question(images=["missing"]), question()],
                                               duplicate=True, checksum="wrong"))
        self.write("bad-png.zip", bank_bytes([question()], png=b"not PNG", hashes={IMAGE: "0" * 64}))
        self.write("valid.zip", bank_bytes([question()]))
        self.write("bad-version.zip", bank_bytes([question()], version=True))
        report = banks.audit_delivery(self.delivery)
        archives = {doc["archive"][0]: doc for doc in report["archives"]}
        self.assertEqual(archives["broken.zip"]["kind"], "unreadable")
        self.assertIn("무압축", str(archives["compressed.zip"]["failures"]))
        fields = str(archives["bad-fields.zip"]["failures"])
        for message in ("ZIP 경로 중복", "문항 ID 중복", "이미지 참조 오류", "bank.json SHA-256 불일치"):
            self.assertIn(message, fields)
        self.assertIn("PNG 검증 실패", str(archives["bad-png.zip"]["failures"]))
        self.assertIn("이미지 SHA-256 불일치", str(archives["bad-png.zip"]["failures"]))
        self.assertIn("format 1", str(archives["bad-version.zip"]["failures"]))
        self.assertEqual(archives["valid.zip"]["failures"], [])
        self.assertEqual(report["cross_package_groups"][0]["status"], "hold")
        self.assertIn("package_integrity_failure", report["cross_package_groups"][0]["reasons"])

    def test_missing_manifest_and_size_limit(self):
        with zipfile.ZipFile(self.delivery / "partial.zip", "w") as archive:
            archive.writestr("bank.sha256", "0" * 64)
        self.write("large.zip", bank_bytes([question()]))
        report = banks.audit_delivery(self.delivery)
        self.assertIn("bank.json", str(report["archives"][1]["failures"]))
        self.assertEqual(banks.BANK_LIMIT, 240 * 1024**2)
        with patch.object(banks, "BANK_LIMIT", 350):
            report = banks.audit_delivery(self.delivery)
        self.assertIn("240 MiB", str(report["archives"][0]["failures"]))

    def test_rejects_nonstored_local_header_even_when_directory_says_stored(self):
        content = bytearray(bank_bytes([question()]))
        struct.pack_into("<H", content, 8, zipfile.ZIP_DEFLATED)
        self.write("local-header.zip", content)
        report = banks.audit_delivery(self.delivery)
        self.assertIn("로컬 헤더", str(report["archives"][0]["failures"]))

    def test_practical_self_grading_needs_no_selected_options(self):
        row = question(type="calculation", subject="실기", options=[], explanations=[IMAGE],
                       answer=dict(kind="self", ids=[], page=2))
        self.write("practical.zip", bank_bytes([row]))
        self.assertEqual(banks.audit_delivery(self.delivery)["summary"]["failures"], 0)


if __name__ == "__main__":
    unittest.main()
