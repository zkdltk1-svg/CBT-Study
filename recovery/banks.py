"""Offline integrity audit for delivery archives and their format-1 banks."""

import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import unicodedata
import warnings
import zipfile
import zlib

from PIL import Image


BANK_LIMIT = 240 * 1024**2
BANK_FILES = {"bank.json", "bank.sha256"}
IMAGE_PATH = re.compile(r"images/[\w-]+\.png", re.ASCII)
ANSWER_KINDS = {"single", "multiple", "all", "none", "unknown", "self"}
QUESTION_TYPES = {"choice", "written", "calculation"}
KEY_FIELDS = ("certificate", "track", "year", "round", "subject", "number")
ZIP_ERRORS = (OSError, EOFError, RuntimeError, ValueError, zipfile.BadZipFile, zlib.error, lzma.LZMAError)
PNG_ERRORS = (*ZIP_ERRORS, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning)
FIRE_SUBJECT = "소방전기시설의 구조 및 원리"
FIRE_SUBJECT_ALIASES = {
    "소방전기시설의구조및원리", "소방전기시설구조및원리", "소방전기시설의구조와원리",
    "소방전기설비의구조및원리", "소방시설의구조및원리",
}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def label(value):
    if type(value) not in (int, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", str(value)).split())


def positive_int(value):
    return type(value) is int and 0 < value <= 2**53 - 1


def normalize_round(value):
    raw = label(value)
    single = re.fullmatch(r"(?:제\s*)?([0-9]+)\s*(?:회)?(?:\s*\([^)]+\))?", raw)
    if single:
        return f"{single[1].lstrip('0') or '0'}회"
    combined = re.fullmatch(
        r"(?:제\s*)?([0-9]+)\s*(?:회\s*)?[·・&,/~–—-]\s*"
        r"(?:제\s*)?([0-9]+)\s*(?:회\s*)?(?:통합|combined)?", raw, re.I,
    )
    if combined:
        first, second = sorted((part.lstrip("0") or "0" for part in combined.groups()),
                               key=lambda part: (len(part), part))
        return f"{first}·{second}회 통합"
    return raw


def comparison_key(question, bank):
    certificate = label(question.get("certificate") or bank.get("certificate"))
    subject = label(question.get("subject"))
    track = label(question.get("track") or bank.get("track"))
    if not track:
        practical = subject == "실기" or question.get("type") in ("written", "calculation")
        track = "실기" if practical else "필기"
    track = {"written": "필기", "practical": "실기"}.get(track, track)
    year = re.fullmatch(r"([0-9]{4})(?:\s*년)?", label(question.get("year")))
    round_label = normalize_round(question.get("round"))
    number = label(question.get("number")).lstrip("0")
    if not (certificate and year and round_label and subject and re.fullmatch(r"[0-9]+", number)):
        return None
    if (certificate.replace(" ", "") == "소방설비기사(전기)" and track == "필기"
            and year[1] == "2021" and round_label == "4회"
            and len(number) == 2 and "66" <= number <= "80"
            and subject.replace(" ", "") in FIRE_SUBJECT_ALIASES):
        subject = FIRE_SUBJECT
    return certificate, track, year[1], round_label, subject, number


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JSON 키 중복")
    return result


def valid_reference(path):
    return isinstance(path, str) and IMAGE_PATH.fullmatch(path) is not None


def question_errors(question, hashes):
    if not isinstance(question, dict):
        return ["문항 객체 누락"]
    errors = []
    if not isinstance(question.get("id"), str) or not question["id"].strip():
        errors.append("문항 ID 누락")
    if not positive_int(question.get("rev")):
        errors.append("rev 값 오류")
    kind = question.get("type")
    if not isinstance(kind, str) or kind not in QUESTION_TYPES:
        errors.append("type 값 오류")
    status = question.get("status")
    if status not in ("ready", "review", "extracted"):
        errors.append("status 값 오류")
    for field in ("images", "explanations"):
        refs = question.get(field)
        if not isinstance(refs, list) or (field == "images" and not refs):
            errors.append(f"{field} 배열 누락")
        elif any(not valid_reference(ref) or ref not in hashes for ref in refs):
            errors.append(f"{field} 이미지 참조 오류")
    options = question.get("options")
    if (not isinstance(options, list) or any(type(item) is not int for item in options)
            or len(set(options)) != len(options)):
        errors.append("options 값 오류")
        options = []
    answer = question.get("answer")
    if not isinstance(answer, dict):
        return [*errors, "answer 객체 누락"]
    answer_kind, ids = answer.get("kind"), answer.get("ids")
    if (not isinstance(answer_kind, str) or answer_kind not in ANSWER_KINDS
            or not isinstance(ids, list)
            or any(type(item) is not int or item not in options for item in ids)):
        return [*errors, "answer kind/ids 값 오류"]
    if answer_kind in ("none", "all", "self") and ids:
        errors.append("정답 유형에 불필요한 번호")
    if status == "ready":
        valid_answer = (
            len(options) >= 2 and (
                answer_kind in ("all", "none")
                or (answer_kind == "single" and len(ids) == 1)
                or (answer_kind == "multiple" and ids and len(set(ids)) == len(ids))
            )
            if kind == "choice" else answer_kind == "self" and question.get("explanations")
        )
        if not (positive_int(answer.get("page")) and valid_answer):
            errors.append("ready 문항의 정답 또는 출처 오류")
    return errors


def verify_images(archive, names, hashes, failures):
    pngs = {name for name in names if name.lower().endswith(".png")}
    for name in sorted(pngs | hashes.keys()):
        expected = hashes.get(name)
        if not valid_reference(name):
            failures.append(f"이미지 경로 오류: {name}")
        if not isinstance(expected, str) or re.fullmatch(r"[0-9a-f]{64}", expected) is None:
            failures.append(f"이미지 SHA-256 누락 또는 형식 오류: {name}")
        if name not in names:
            failures.append(f"이미지 파일 누락: {name}")
            continue
        if names[name] != 1:
            continue
        try:
            data = archive.read(name)
            if expected is not None and sha256(data) != expected:
                failures.append(f"이미지 SHA-256 불일치: {name}")
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                    image.verify()
        except PNG_ERRORS as error:
            failures.append(f"PNG 검증 실패: {name} ({type(error).__name__})")


def stored_layout(source, archive, size):
    """Check the sequential local records consumed by the CBT importer."""
    position = 0
    items = sorted(archive.infolist(), key=lambda item: item.header_offset)
    for item in items:
        if item.header_offset != position or position + 30 > size:
            return False
        source.seek(position)
        header = source.read(30)
        if len(header) != 30 or header[:4] != b"PK\x03\x04":
            return False
        flags, method = struct.unpack_from("<HH", header, 6)
        packed, unpacked, name_size, extra_size = struct.unpack_from("<IIHH", header, 18)
        if (method != zipfile.ZIP_STORED or flags & 9
                or packed != item.compress_size or unpacked != item.file_size or packed != unpacked
                or source.read(name_size) != item.orig_filename.encode("utf-8")):
            return False
        position += 30 + name_size + extra_size + packed
    source.seek(size - 22)
    end = source.read(22)
    if len(end) != 22 or end[:4] != b"PK\x05\x06":
        return False
    disk, directory_disk, disk_count, total, length, start, comment = struct.unpack_from("<4H2IH", end, 4)
    return (disk == directory_disk == comment == 0 and disk_count == total == len(items)
            and start == position and start + length == size - 22)


def inspect_bank(source, archive, size, names, document, rows):
    failures = document["failures"]
    document["pngs"] = sum(count for name, count in names.items() if name.lower().endswith(".png"))
    missing = BANK_FILES - names.keys()
    if missing:
        failures.append(f"은행 필수 파일 누락: {', '.join(sorted(missing))}")
    if size > BANK_LIMIT or sum(item.file_size for item in archive.infolist()) > BANK_LIMIT:
        failures.append("은행 ZIP 240 MiB 제한 초과")
        return
    if any(item.compress_type != zipfile.ZIP_STORED or item.flag_bits & 9
           for item in archive.infolist()):
        failures.append("은행 ZIP은 무압축 저장 형식이어야 합니다")
        return
    if not stored_layout(source, archive, size):
        failures.append("은행 ZIP 로컬 헤더 또는 종료 정보 오류")
        return
    if missing or any(names[name] != 1 for name in BANK_FILES):
        return
    metadata = archive.read("bank.json")
    if archive.read("bank.sha256") != sha256(metadata).encode("ascii"):
        failures.append("bank.json SHA-256 불일치")
    bank = json.loads(metadata.decode("utf-8"), object_pairs_hook=unique_object)
    if (not isinstance(bank, dict) or type(bank.get("format")) is not int or bank["format"] != 1
            or not isinstance(bank.get("id"), str) or not bank["id"].strip()
            or not positive_int(bank.get("version")) or not isinstance(bank.get("questions"), list)
            or not isinstance(bank.get("hashes"), dict)):
        failures.append("bank.json format 1 구조 오류")
        return
    document["bank_id"] = bank["id"]
    document["question_rows"] = len(bank["questions"])
    # Our own three-item sample uses 예제/연습 in place of a real sitting.
    # Do not extend this exception to unrelated banks with the same title.
    sample = Path(__file__).resolve().parents[1] / 'app/sample.zip'
    demo = False
    if bank["id"] == "original-demo" and sample.is_file():
        with zipfile.ZipFile(sample) as demo_zip:
            demo = demo_zip.read("bank.json") == metadata
    document["sample"] = demo
    seen_ids = set()
    for index, question in enumerate(bank["questions"], 1):
        errors = question_errors(question, bank["hashes"])
        if isinstance(question, dict):
            item_id = question.get("id")
            if isinstance(item_id, str):
                if item_id in seen_ids:
                    errors.append(f"문항 ID 중복: {item_id}")
                seen_ids.add(item_id)
            key = comparison_key(question, bank)
            if demo:
                pass
            elif key is None:
                errors.append("비교 필드 오류 (자격증·연도·회차·과목·번호)")
            elif not errors:
                rows[key].append({
                    "archive": document["archive"], "row": index, "id": item_id,
                    "subject": question["subject"], "answer_kind": question["answer"]["kind"],
                    "answer_ids": question["answer"]["ids"],
                })
        failures.extend(f"문항 행 {index}: {error}" for error in errors)
    verify_images(archive, names, bank["hashes"], failures)


def inspect_zip(source, size, location, documents, rows):
    document = dict(archive=location, kind="unreadable", question_rows=0, pngs=0, failures=[])
    documents.append(document)
    try:
        with zipfile.ZipFile(source) as archive:
            names = Counter(item.orig_filename for item in archive.infolist())
            for name, count in sorted(names.items()):
                if count > 1:
                    document["failures"].append(f"ZIP 경로 중복: {name}")
            nested = [item for item in archive.infolist()
                      if not item.is_dir() and item.filename.lower().endswith(".zip")]
            if BANK_FILES & names.keys():
                document["kind"] = "bank"
                inspect_bank(source, archive, size, names, document, rows)
            else:
                document["kind"] = "bundle" if nested else "other"
            if nested:
                for item in nested:
                    if names[item.orig_filename] != 1:
                        continue
                    child_location = [*location, item.orig_filename]
                    try:
                        # ZipFile seeks while reading a child. Buffer it once to avoid
                        # repeatedly decompressing earlier bytes in the wrapper.
                        with archive.open(item) as child, tempfile.SpooledTemporaryFile(
                            max_size=8 * 1024**2
                        ) as spool:
                            shutil.copyfileobj(child, spool)
                            inspect_zip(spool, item.file_size, child_location, documents, rows)
                    except ZIP_ERRORS as error:
                        document["failures"].append(
                            f"내부 ZIP 읽기 실패: {item.orig_filename} ({type(error).__name__})")
    except ZIP_ERRORS as error:
        document["failures"].append(f"ZIP 또는 bank.json 읽기 실패 ({type(error).__name__})")


def compare_packages(rows, invalid_archives):
    locations_by_id = defaultdict(set)
    for key, members in rows.items():
        for member in members:
            locations_by_id[member["id"]].add(key)

    groups = []
    for key, members in sorted(rows.items()):
        packages = Counter(tuple(member["archive"]) for member in members)
        conflicting_id = any(len(locations_by_id[member["id"]]) > 1 for member in members)
        if len(members) < 2 and not conflicting_id:
            continue
        anchor = min((member["id"] for member in members), key=lambda item: (len(item), item))
        ids = {member["id"] for member in members}
        answers = {(member["answer_kind"], tuple(member["answer_ids"])) for member in members}
        has_prefix_evidence = all(
            item == anchor or (item.endswith(anchor) and item[-len(anchor) - 1] in "-_:."
                               and item[:-len(anchor)].strip("-_:. "))
            for item in ids
        )
        reasons = []
        if any(count > 1 for count in packages.values()):
            reasons.append("multiple_rows_in_package")
        if packages.keys() & invalid_archives:
            reasons.append("package_integrity_failure")
        if conflicting_id:
            reasons.append("id_used_for_different_question_keys")
        if len(answers) > 1:
            reasons.append("conflicting_answers")
        if not has_prefix_evidence:
            reasons.append("insufficient_id_evidence")
        evidence = None
        if not reasons:
            evidence = "identical_id" if len(ids) == 1 else "prefixed_id_suffix"
        groups.append(dict(key=dict(zip(KEY_FIELDS, key)), status="hold" if reasons else "match",
                           evidence=evidence, reasons=reasons, members=members))
    return groups


def audit_delivery(delivery):
    documents = []
    rows = defaultdict(list)
    failures = []

    def directory_error(error):
        failures.append(f"배포 폴더 읽기 실패 ({type(error).__name__})")

    for root, directories, files in os.walk(delivery, onerror=directory_error):
        directories.sort()
        for filename in sorted(files):
            if not filename.lower().endswith(".zip"):
                continue
            path = Path(root) / filename
            if path.is_symlink() or not path.is_file():
                continue
            location = [path.relative_to(delivery).as_posix()]
            try:
                with path.open("rb") as source:
                    inspect_zip(source, os.fstat(source.fileno()).st_size, location, documents, rows)
            except OSError:
                failures.append(f"ZIP 파일 정보 읽기 실패: {location[0]}")
    banks = [document for document in documents if document["kind"] == "bank"]
    if not banks:
        failures.append("문제은행 ZIP을 찾지 못했습니다")
    invalid = {tuple(doc["archive"]) for doc in documents if doc["failures"]}
    groups = compare_packages(rows, invalid)
    summary = dict(documents=len(banks), bundles=sum(doc["kind"] == "bundle" for doc in documents),
                   question_rows=sum(doc["question_rows"] for doc in banks),
                   pngs=sum(doc["pngs"] for doc in banks),
                   failures=len(failures) + sum(len(doc["failures"]) for doc in documents),
                   matches=sum(group["status"] == "match" for group in groups),
                   holds=sum(group["status"] == "hold" for group in groups))
    direct = [b for b in banks if len(b["archive"]) == 1]
    direct_summary = dict(documents=len(direct), question_rows=sum(b["question_rows"] for b in direct),
                          pngs=sum(b["pngs"] for b in direct),
                          failures=sum(len(b["failures"]) for b in direct))
    return dict(schema=1, private=True, automatic_approval=False, summary=summary,
                direct_summary=direct_summary,
                failures=failures, archives=documents, cross_package_groups=groups)


def main(argv=None):
    parser = argparse.ArgumentParser(description="배포 ZIP의 문제은행을 오프라인에서 검사합니다.")
    parser.add_argument("--delivery", required=True, type=Path, help="배포 ZIP을 검색할 폴더")
    parser.add_argument("--report", required=True, type=Path, help="비공개 JSON을 저장할 새 파일")
    args = parser.parse_args(argv)
    if not args.delivery.is_dir():
        parser.error("배포 폴더를 찾을 수 없습니다")
    if args.report.suffix.lower() != ".json" or args.report.exists():
        parser.error("보고서는 아직 존재하지 않는 .json 파일을 지정하세요")
    report = audit_delivery(args.delivery)
    try:
        payload = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8", "backslashreplace")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(args.report, flags, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(payload + b"\n")
    except (OSError, UnicodeError) as error:
        print(f"보고서 저장 실패 ({type(error).__name__})", file=sys.stderr)
        return 2
    print("은행 {documents}개 · 배포 묶음 {bundles}개 · 문항 {question_rows}행 · PNG {pngs}개"
          " · 실패 {failures}건 · 일치 {matches}그룹 · 보류 {holds}그룹".format(**report["summary"]))
    return int(bool(report["summary"]["failures"] or report["summary"]["holds"]))


if __name__ == "__main__":
    sys.exit(main())
