# CBT-Study 개발 지침 및 인수인계

## 프로젝트 상태

- 목적: 기출문제를 로컬에서 정리하고 브라우저 PWA로 안전하게 학습하는 CBT 앱과 변환/검증 도구를 유지합니다.
- 현재 작업 기준일: 2026-11-25. 앱과 V2, V3~V3.6 개발 결과를 보존합니다. V3 자동 생성 검토와 직접 제작 문제은행은 별도 트랙입니다.
- 직접 제작 진행 상태: 2025-02-07 제1회 필기 80문항은 수동 원문 대조·기존 앱 검증 완료. 전체 교재는 미완료. `210028.jpg`에서 2025-05-21 제2회 표제는 확인했으나 해당 회차 제작·검증은 시작되지 않았습니다.
- V3.6 평가 상태: 103문항 비맹검 원본 대조에서 58 REVIEWED_PASS, 45 NEEDS_FIX, AUTO_PASS 0. 48개의 검토 통과 문항만 두 개의 단일 이미지 ZIP으로 보존했습니다. 100문항 완전 독립 좌표 기준은 아직 완료되지 않았습니다.
- V3.2의 108/108 결과는 번호 띠 독립 표본의 번호 검출만 뜻하며 답·해설·영역 검증이 아닙니다.
- 매 작업 시작 시 `BANK-PROGRESS.json`, `BANK-RULES.md`, `BANK-VERIFICATION.md`, `V3.2-DEVELOPMENT-STATUS.md`와 필요한 버전 보고서를 읽습니다. 현황을 추정으로 완료 처리하지 않습니다.

## 보존 및 데이터 경계

- 기존 `app/`과 은행/문항/풀이/학습 기록을 지우거나 초기화하지 않습니다. 앱 DB 스키마, 서비스 워커 캐시, 기존 ZIP 규격 변경은 필요한 작업에서만 다룹니다.
- 원본 PDF/JPG는 읽기 전용입니다. 새 추출은 원본에서 새 출력으로 만들며 `private/` 로컬 경로를 사용합니다.
- `private/`에는 교재, 파생 이미지, ZIP 은행, OCR 캐시, 사용자/작업 상태가 있습니다. 폴더를 통째로 Git에 추가하지 않습니다. 사용자가 요청한 검토용 결과 ZIP만 `artifacts/`에 둘 수 있으며, 원본 PDF/JPG, 은행 ZIP, 검증 이미지, OCR 캐시, 브라우저 기록, 인증정보는 제외합니다.
- 실제 브라우저 사용자 기록은 로컬 IndexedDB에 있습니다. 회귀 검사는 격리된 브라우저 컨텍스트를 사용하고 기존 사용자 프로필을 열거나 기록을 변경하지 않습니다.
- 로컬 LLM, Ollama 및 외부 LLM API를 호출하거나 설치/설정/테스트하지 않습니다. 프로젝트에서 LLM을 사용하지 않는 것이 현재 정책입니다.
- 인증정보, API 키, 쿠키, 개인 환경설정, PC 사용자 이름이 든 절대 경로를 저장소에 넣지 않습니다. 소스/문서/상태 파일은 저장소 상대 경로를 사용합니다.

## 주요 경로

- `app/`: PWA 사용자 인터페이스, ZIP archive 처리, 오프라인 캐시 및 시험 규칙.
- `bank.py`, `converter.py`, `ocr.ps1`, `ocr_worker.ps1`, `launch_converter.py`: Windows 변환기.
- `v2/`: PDF 분석, OCR 엔진 선택, 교재 프로파일, 추출 후보, 품질/독립 평가/보고서.
- `v3/`: 시각 조사, 번호 후보, 프로파일 초안과 페이지 연결 분석. 자동 승인기가 아닙니다.
- `tests/`: Python 및 Node 회귀 검사.
- `private/`: 별도 이전/백업 데이터. Git에 올리지 않습니다.

## Windows 개발 환경

Python 3.11 이상(Tcl/Tk 포함), Node.js 20 이상이 필요합니다. 변환기는 기본 `requirements.txt`; V2/V3 분석 및 자동 테스트는 `requirements-v2-optional.txt`도 설치합니다. 브라우저 검사는 필요할 때만 `requirements-test.txt`를 설치하고 Playwright Chromium을 준비합니다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-v2-optional.txt
```

실행: `Start-CBT.cmd`, `Start-Converter.cmd`. 수동 실행은 `py -3 serve.py`, `.\.venv\Scripts\python.exe converter.py`입니다.

기본 회귀:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_v*.py' -v
node tests/flows.mjs
```

브라우저 테스트는 별도 격리 브라우저가 준비된 경우 `.\.venv\Scripts\python.exe tests/browser_v32.py` 등 해당 스크립트를 실행합니다. 각 스크립트의 실제 Chrome/Playwright 요구사항과 개인 프로필 격리 조건을 확인합니다.

## 직접 제작 트랙 재개

1. 로컬 데이터 ZIP을 프로젝트 루트에 풀고 필요한 원본 교재를 `private/input/`에 별도로 복사합니다. [LOCAL-DATA-RESTORE.md](LOCAL-DATA-RESTORE.md)를 따릅니다.
2. `BANK-PROGRESS.json`과 저장된 좌표 manifest를 읽습니다. 완료된 1~80번을 다시 분석하지 않습니다.
3. `210028.jpg`부터 10~20쪽 단위로 원본에 인쇄된 날짜/회차/과목을 확인합니다. 이전 회차의 정답 순서나 좌표를 복사하지 않습니다.
4. 원본 픽셀에서 문제/해설을 추출하고 각 이미지와 인쇄 답을 직접 검토합니다. 의심 항목은 보류합니다.
5. ZIP 재생성 및 기존 앱 격리 검사 후에만 해당 범위를 완료로 기록합니다. 전체 책의 모든 필수 회차가 원본 검토·추출·앱 검증되기 전에는 `full_book_complete`를 true로 바꾸지 않습니다.

직접 제작 스크립트는 현재 `private/work/direct-bank/`에 보관된 로컬 데이터입니다. 인수인계 ZIP에 포함된 경우 프로젝트 상대 경로를 유지해 복원합니다. 패키징용 코드 실행은 검토를 대신하지 않습니다.

## 변경 검증 기준

- 사용자가 지정한 보존 원칙과 현재 버전의 미완료 범위를 유지합니다. 추가 기능 구현보다 인수인계된 재개 항목을 우선합니다.
- 숫자 일치율이나 confidence만으로 답/해설/경계를 승인하지 않습니다. 개발 표본과 독립 평가 표본을 분리합니다.
- 교재 해설을 자동 생성/보충하거나 출처 없는 정답을 만들지 않습니다.
- 테스트가 실패하면 결과와 환경 한계를 그대로 기록합니다. 실행하지 않은 검사에 통과 표시를 하지 않습니다.
- 작업 내용, 실행 명령, 확인 범위, 미완료 범위, 재개 지점을 관련 보고서에 상대 경로로 기록합니다.
