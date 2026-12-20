# CHANGELOG

## 2026-12-19 · 계산기 상단 조작 버튼 (v59)

- 이동·접기·닫기를 계산창 위로 옮겼습니다.
- `python tests/browser_calculator.py` 통과. Chromium에서 최소 크기 배치와 조작을 확인했습니다. 실기기는 미검증입니다.

## 2026-12-19 · 계산창 상단 배치 (v58)

- 모델명과 로고를 제거하고 이동, 접기, 닫기 버튼을 아래로 옮겼습니다.
- `python tests/browser_calculator.py` 통과. Chromium에서 확인했으며 실기기는 미검증입니다.

## 2026-12-19 · 계산기 크기 축소 (v57)

- 휴대폰 216×340, 큰 화면 280×550으로 기본 크기를 줄이고 176×280까지 조절할 수 있게 했습니다.
- `python tests/browser_calculator.py` 통과. Chromium에서 최소 크기와 긴 수식을 확인했고 실제 기기는 미검증입니다.


## 2026-12-19 · 계산기 검정 모델 고정 (v56)

- 검은색 2nd edition만 표시하고 외형 선택 메뉴를 제거했습니다. 긴 수식 맞춤과 접기는 유지합니다.
- `python tests/browser_calculator.py`로 Chromium에서 검사했습니다. 실기기 확인은 남아 있습니다.
## 2026-12-19 · 계산기 표시 개선 (v55)

- 은색 PLUS와 검정 2nd 외형을 선택하고 기기별로 저장합니다. 계산 기능은 동일합니다.
- 긴 수식은 표시 폭에 맞춰 축소하고 결과를 아래에 표시합니다. 휴대폰용 크기와 접기 기능을 추가했습니다.
- 확인한 명령은 `node tests/flows.mjs`, `python tests/browser_calculator.py`, `python tests/browser_fullscreen.py`, `python tests/browser_scratchpad.py`입니다. Chromium에서 확인했으며 실제 모바일 기기는 미검증입니다.

## 2026-12-14 · 백업과 복원, 학습 서재, 교재 검토

- 프로그램과 로컬 교재를 SHA-256으로 검증하는 보관소, 증분 백업, 새 폴더 복원 및 독립 복구 실행기를 추가했습니다.
- 다중 탭에서 저장한 최신 기록을 백업합니다. 삭제 확인 중 관련 기록이 바뀌면 작업을 취소합니다. 기존 ZIP과 JSON 백업을 유지하며 큰 은행의 전체 백업은 `.cbtbackup`을 사용합니다.
- 회차별·전권 문항의 원본 근거와 정답이 일치할 때 이력을 연결합니다. 과거 시험의 문항 버전과 채점 근거는 보존합니다.
- 미응답과 채점 제외를 진도에서 제외하고, 저장된 북마크와 모르는 문제의 해제를 반영했습니다. 추천 복습, 최근 7일 통계, 확신도, 채점 후 메모를 지원합니다.
- 대형 문제은행의 이미지를 내용별로 나누어 저장하고 현재 문항과 주변 문제를 우선 표시합니다. 이전 저장 방식은 사용자가 최적화를 선택하기 전까지 유지됩니다.
- PDF·JPG 원본과 검수 근거를 재검사하고 기존 출력을 보호합니다. 변환기에서 검토 사유별 검색, 시험 정보 일괄 수정, 원문·추출 영역 비교, 회차별·연도별·전권 ZIP 발행을 지원합니다.
- [검증 결과](docs/RELEASE-CHECKS.md)와 [검토 안내](docs/CONVERTER.md)를 추가했습니다. 아래는 과거 버전의 기록입니다. 교재별 최신 진행 상태는 [BANK-PROGRESS.json](BANK-PROGRESS.json)을 따릅니다.

## 2.0.0-dev1 — 2026-11-25

개발 버전입니다. 고정밀 전권 자동 승인 목표는 아직 달성하지 못했습니다.

- 기존 CBT Study와 ZIP/JSON format 1, 문항 ID·개정·학습 데이터 구조를 유지했습니다. 학습 앱 소스는 변경하지 않았습니다.
- 개발 전 소스·교재·기존 작업을 복사하고 SHA-256 목록을 저장했습니다.
- 전체 페이지 구조 조사, 대표 페이지 선정, 교재 프로파일 버전·규칙·수정 이력, JSON 가져오기/내보내기를 추가했습니다.
- PDF 내장 좌표·폰트·색상·이미지·벡터 근거와 Windows 한국어 OCR, 원본 표식 OpenCV 탐지, 선택적 Tesseract 어댑터를 연결했습니다.
- 페이지 단위 SQLite 캐시·작업 잠금·체크포인트·중단/재개·메모리 제한을 추가했습니다. 최종 이미지는 원본 PDF에서 렌더링합니다.
- 인쇄 정답 근거, 문제/해설 분리, 부모/소문항·배점 후보, 검증 점수·등급·보류 목록·선택적 재처리 이력을 추가했습니다.
- 로컬 Ollama 구조화 JSON·스키마/근거 검사·실패 격리·원격 모델 차단을 추가했습니다. 초기 응답 거부 후 스키마를 강화해 시험 문장의 JSON·근거 검사를 통과했습니다. 교재 전체 정확도는 미검증입니다.
- 독립 기준 문항을 이용한 규칙 후보 평가·회귀 거부/복구와 사용자 수정의 개선 후보 기록을 추가했습니다.
- Start-Converter.cmd가 프로젝트 가상환경을 우선 사용합니다. 기존 편집 기능을 유지하고 전체 자동 변환·프로파일 UI·진행 표시를 추가했습니다.
- 동시 JSON 저장의 임시 파일 충돌과 Windows 교체 잠금 오류를 수정했습니다.
- 문제은행/작업 저장 경로로 원본 PDF를 선택해도 덮어쓰지 못하도록 차단했습니다. 프로파일 저장 중 실행 충돌도 차단했습니다.
- Tesseract를 프로젝트 내부에 준비하고 6페이지에서 비교했습니다. TSV 원문 인용 부호로 여러 줄이 합쳐지는 파싱 오류를 수정했습니다. 추가 답 표식 규칙은 개발 검증에서 기존 정답 2건의 회귀가 확인돼 적용을 거부했습니다.
- 신규 자동화 테스트, 실제 Chrome 새 ZIP 회귀 검사, 원본 보존 및 산출물 해시 검사, 상태/정확도/성능 보고서를 추가했습니다.

정답표 전자동 매칭, 안전한 자동 페이지 연결, 모든 교재의 95% 자동 승인 및 각 100~200문항 독립 정확도 검증은 미완료입니다. 세부 내용은 DEVELOPMENT-STATUS.md를 확인하세요.

## 2026-11-25 — V3.6 개발 체크포인트 및 인수인계

- 보존된 V3.3~V3.6 모듈, 단위 검사, 정확도·성능 보고서와 103문항 검토 보고서를 저장소에 추가했습니다.
- 103문항 수동 원본 대조: 58 REVIEWED_PASS, 45 NEEDS_FIX, AUTO_PASS 0. REVIEWED_PASS 중 단일 조각 48문항만 기존 앱 호환성 검사를 거쳐 두 ZIP에 보관했습니다. ZIP과 원본 자료는 Git에서 제외합니다.
- 직접 제작 트랙의 2025-02-07 제1회 80문항 완료 상태를 유지합니다. 다음 `210028.jpg`는 2025-05-21 제2회로 확인됐지만 제작과 검증은 미완료입니다.
- 업로드 전 회귀: Python 55개, Node 앱 컨트롤러 회귀, 의존성 `pip check` 통과. 이번 실행에서 실제 Chrome 검사는 Playwright 부재로 재실행하지 않았습니다.
- 로컬 LLM/Ollama 및 외부 LLM API 사용 금지, 자동 승인 0건, 전체 교재 미완료 상태를 유지합니다.
- 별도 재개용 ZIP에는 테스트 로그와 검토 JSON만 추가했습니다. `private/` 전체 및 원본/생성 은행 자료는 계속 Git에서 제외합니다.

## iPad 분할 학습과 풀이 노트
- 화면분할 ON(너비 720px 이상)에서 세로는 문제 위·해설 아래, 가로는 문제 왼쪽·해설 오른쪽으로 배치합니다. 구분선을 끌면 방향별로 비율이 저장됩니다.
- 채점 전에는 필기장이 기본으로 열립니다. 노트 끄기와 켜기로 기본값을 바꿀 수 있습니다. 채점 후 해설로 전환되며 노트를 다시 열어 풀이를 비교할 수 있습니다. 상단 정답 보기는 답만 미리 표시합니다.
- 필기 영역은 펜과 마우스를 받고 터치를 무시합니다. 문항별 임시 필기는 새로고침 또는 다른 학습 세션으로 전환하면 사라지며 백업에 포함되지 않습니다.
- 검증은 `node tests/flows.mjs`와 `python tests/browser_scratchpad.py`로 진행했습니다. 모의 DOM에 누락된 setAttribute를 추가한 뒤 회귀 검사 11개 묶음이 통과했습니다. Chromium에서 예제 ZIP으로 세로·가로 분할, 구분선 조절, 모의 펜 및 터치, 지우개, 취소, 채점 전환을 확인했습니다. 실제 iPad Safari/Chrome에서 손바닥을 올린 채 Apple Pencil 필기와 회전 확인이 남았습니다.

## iPad 필기 끊김 보완
- 첫 좌표에서 임시 획을 등록하고 입력 취소 시 보존합니다. WebKit에서 펜 포인터가 중단되어도 스타일러스 터치가 남아 있으면 이어서 그립니다. 하단 진행 표시와 조작 버튼의 텍스트 선택을 제한했습니다.
- `node tests/flows.mjs` 11개 묶음과 `python tests/browser_scratchpad.py` 통과. Chromium 모의 이벤트에서 손바닥과 펜의 동시 입력, 포인터 취소 후 이어 쓰기, 캡처 손실 시 점 유지와 실행 취소를 확인했습니다. 실기기에서는 iPad Chrome에서 손바닥을 대고 짧은 획을 반복하는 검사가 남았습니다.

## 풀이 노트 모두 지우기
- 지우개를 현재 문항의 모두 지우기로 교체했습니다. 펜슬은 항상 활성화됩니다. 지우기 취소로 최근에 비운 필기를 복구할 수 있습니다.
- `node tests/flows.mjs`와 `python tests/browser_scratchpad.py` 통과. Chromium에서 여러 획 삭제·복구, 한 획 취소, 다른 문항 필기 보존을 확인했습니다. 실제 iPad에서는 버튼 조작 확인이 남았습니다.

## 채점 방식의 해설 같이 보기
- 서재의 채점 방식과 학습 설정에서 선택하면 문항을 열 때 원문 해설을 표시합니다. 빠른 문답과는 서로 배타적이며 모의시험에는 적용하지 않습니다.
- 가로는 문제·해설·필기 순서로, 세로는 위쪽 문제·해설과 아래쪽 필기로 배치합니다. 분할을 끄거나 너비가 720px 미만이면 채점 전에도 해설 탭을 열 수 있습니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 회전, 채점 전 해설, 채점 후 필기 유지, 좁은 화면과 시험 중 해설 숨김을 확인했습니다. iPad 실기기 검증은 남았습니다.

## 해설 같이 보기 전용 읽기 화면
- 답안 선택·주관식 입력·채점·제출 버튼을 제외하고 문제와 해설이 필기 영역 앞까지 채워지도록 변경했습니다. 일반 학습과 모의시험은 기존 동작을 유지합니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 세로·가로·좁은 화면, 숫자 키 무응답, 필기 유지와 모의시험 답안란을 확인했습니다. iPad 실기기 검증은 남았습니다.

## 풀이 노트 두 손가락 탭
- 필기 영역을 두 손가락으로 짧게 탭하면 실행 취소 버튼과 같은 동작을 합니다. 펜 사용 중이거나 접촉 면적이 큰 경우, 이동 또는 장시간 터치에는 동작하지 않도록 제한했습니다.
- `node tests/flows.mjs`, `python tests/browser_scratchpad.py`, `python tests/browser_together.py` 통과. Chromium에서 한 획 취소, 모두 지우기 복구와 한 손가락·세 손가락·이동·길게 누르기 제외를 확인했습니다. iPad 실기기에서 제스처 감도 확인이 남았습니다.

## 두 손가락 탭 인식 보완
- 노트 위 접촉을 개별 추적하고, 먼저 대고 있던 손과 시차가 있는 두 손가락 탭을 구분합니다. 포인터와 터치 이벤트를 모두 지원하며 한 번만 실행합니다.
- 기존 코드에서 먼저 손을 댄 뒤 155ms 간격으로 두 손가락을 올리는 테스트가 실패했습니다. 수정 후 `python tests/browser_scratchpad.py`, `python tests/browser_together.py`, `node tests/flows.mjs` 통과. iPad 실기기의 인식률 확인은 남았습니다.

## 해설 같이 보기 가로 배치
- 왼쪽 67%에 문제와 해설을 위아래 같은 높이로 두고 오른쪽에는 필기장을 배치합니다. 세로 배치는 유지하며 가로 분할 너비는 이전 3열 배치와 별도로 저장합니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 1280×830, 1280×960, 1024×768 가로 배치와 960×1280 세로 전환, 필기 유지를 확인했습니다. iPad 실기기 확인은 남았습니다.

## 문제·해설 이미지 자동맞춤
- 해설도 왼쪽 위에 정렬합니다. 설정에서 문제와 해설 각각 자동맞춤을 켜면 도구 모음과 여백을 제외한 칸 너비와 높이에 맞춰 원본 비율을 유지합니다. 분할선 조절과 회전 시 다시 계산합니다. + 또는 − 로 바꾼 칸만 수동 배율로 전환됩니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 비동기로 불러온 서로 다른 비율의 이미지로 가로·세로 전환, 구분선 이동, 정렬, 잘림과 비율을 검사했습니다. iPad 실기기 확인이 남았습니다.

## 채점 후 문제 아래에 해설 표시
- 학습 서재의 채점 방식과 풀이 중 설정에서 켤 수 있습니다. 채점 전에는 문제만 표시하고 채점 후 같은 스크롤 영역에 해설을 이어 붙입니다. 문제 크기와 하단 답안 버튼은 유지됩니다.
- 이 옵션을 쓰는 동안 화면 분할과 다음 문항 자동 이동은 일시 중지합니다. 빠른 문답 및 해설 같이 보기와는 별도로 선택하며 모의시험은 제출 전 해설을 숨깁니다.
- `node tests/flows.mjs`, `python tests/browser_inline.py`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. Chromium 549×940에서 즉시·수동 채점과 다음 문항 전환을 확인했습니다. 휴대폰 실기기 확인은 남았습니다.

## 화면분할 노트 버튼 이동
- 노트 전환 버튼을 상단 화면분할과 정답 보기 사이로 이동했습니다. 해설을 보는 동안에는 필기 도구 줄 전체를 숨깁니다.
- `node tests/flows.mjs`, `python tests/browser_scratchpad.py`, `python tests/browser_inline.py`, `python tests/browser_together.py` 통과. Chromium에서 버튼 순서와 필기 보존을 확인했으며 실기기에서는 확인하지 않았습니다.

## 선택 해제 후 과목과 회차 다시 선택
- 회차가 비어 있을 때 과목을 선택하면 모든 연도와 회차가 선택됩니다. 과목이 비어 있을 때 연도나 회차를 선택하면 모든 과목을 포함합니다. 기존에 선택한 범위는 유지합니다.
- `node tests/flows.mjs` 통과. 합성 문제은행에서 두 연도에 걸친 과목의 문항 수와 개별 회차 유지를 확인했습니다. iPad 실기기는 확인하지 않았습니다.

## 좁은 화면 해설 같이 보기
- 너비 720px 미만에서 해설 같이 보기를 선택하면 탭 없이 문제 아래에 해설을 즉시 표시합니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_inline.py` 통과. Chromium에서 너비 500px과 태블릿 전환을 확인했고 실기기 확인은 남았습니다.

## 해설 같이 보기와 분할 OFF
- 화면분할이 비활성인 모든 너비에서 문제 아래에 해설을 표시합니다. 업데이트 설치 시 파일을 다시 받고 앱 스크립트에 버전을 붙였습니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_inline.py`로 분할 전환 및 40% 배율을 확인했습니다. 사용자 기기의 캐시 상태는 확인하지 못했습니다.

## 해설 같이 보기 필기창 전환
- 화면분할에서 상단 필기창 버튼을 끄면 가로·세로 모두 문제와 해설을 좌우 절반씩 표시합니다. 표시 설정을 기억하고 같은 학습 세션에서 다시 켰을 때 필기를 복원합니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_inline.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 가로·세로 전환을 검증했고 iPad 실기기 확인은 남았습니다.

## 필기창을 끈 상태에서 문제와 해설 너비 조절
- 구분선을 좌우로 끌어 문제 너비를 20~80%로 조절합니다. 마지막 비율은 필기창 배치와 별도로 저장됩니다.
- `node tests/flows.mjs`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py`, `python tests/browser_inline.py` 통과. Chromium에서 가로와 세로 드래그 및 비율 복원을 확인했습니다. iPad 실기기 확인은 남았습니다.

## 회차 섞어 풀기와 전체 복습
- 학습 서재에서 양 끝을 포함한 회차 범위를 지정해 모든 과목에서 최대 20문항씩 비복원 추출합니다. 일반 범위 설정과 독립적으로 학습과 모의시험을 시작합니다. 연도가 네 자리인 자료에서 사용할 수 있습니다.
- 오늘의 학습 분량 제한을 없애 복습 대상 전체를 엽니다. 복습할 문항이 없으면 미풀이 전체를 엽니다.
- `node tests/flows.mjs`, `python tests/browser_mixed.py`, `python tests/browser_learning.py` 통과. 합성 문항으로 범위, 중복, 과목별 개수, 86문항 복습을 확인했습니다. 실기기 확인은 남았습니다.

## 학습 기록 겹침 수정
- 기록이 많아도 각 항목의 높이를 유지하고 긴 문제은행 이름은 줄바꿈합니다. 저장된 기록에는 변경이 없습니다.
- `python tests/browser_history.py`로 360px에서 재현 후 360·549·960·1280px에서 합성 기록 20건을 검증했습니다. `python tests/browser_learning.py`, `node tests/flows.mjs` 통과. 휴대폰 실기기는 확인하지 않았습니다.

## 필기 팔레트
- 필기 옆에 테마 전환 펜(라이트 흰색, 다크 검정), 빨강, 파랑, 초록, 노랑, 획 지우개, 모두 지우기, 실행 취소, 다시 실행을 배치했습니다. 지우개는 한 번의 드래그를 한 작업으로 묶습니다. 문항별로 최근 100개 작업까지 취소할 수 있습니다.
- `node tests/flows.mjs`, `python tests/browser_scratchpad.py`, `python tests/browser_together.py` 통과. Chromium에서 테마 전환, 지우개, 취소 및 다시 실행, 두 손가락 탭과 분할 배치를 확인했습니다. 실제 iPad와 Apple Pencil 확인은 남았습니다.

## 태블릿 학습 기록 및 문항 출처
- 기록 목록을 일반 블록으로 쌓고 버튼 높이를 내용에 맞췄습니다. 섞어풀기와 기존 학습 기록 모두 연도와 회차가 있는 문제는 상단에 출처를 표시하며 원문 번호는 상세에 유지합니다.
- `node tests/flows.mjs`, `python tests/browser_history.py`, `python tests/browser_mixed.py`, `python tests/browser_together.py` 통과. Chromium에서 기록 20건의 간격과 문항별 출처 변경을 확인했습니다. iPad 실기기는 확인하지 않았습니다.

## 풀이 화면 간소화
- 상세 버튼과 펼침 영역을 제거하고 출제 연도와 회차는 유지했습니다.
- `node tests/flows.mjs`, `python tests/browser_mixed.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 확인했으며 iPad 실기기는 확인하지 않았습니다.

## 분할 버튼 복원
- 상단과 설정에서 항상 화면 분할을 선택할 수 있습니다. 좁은 화면은 별도로 설정을 저장합니다. 학습 중 분할을 켜면 빠른 문답과 채점 후 하단 해설을 해제합니다.
- `node tests/flows.mjs`, `python tests/browser_inline.py`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. 실기기 테스트는 남아 있습니다.

## 전체화면 전환
- 서재와 풀이 화면 상단에 전체화면 전환 버튼을 추가했습니다. API가 없으면 홈 화면 실행 방법을 안내합니다.
- `node tests/flows.mjs`, `python tests/browser_fullscreen.py`, `python tests/browser_learning.py`, `python tests/browser_together.py` 통과. 실제 iPad의 지원 여부는 브라우저에 따라 다릅니다.

## 가로 필기창 최대 너비 조절
- 해설 같이 보기 가로 화면에서 필기창 최대 비율만 50%에서 70%로 늘렸습니다.
- `node tests/flows.mjs`, `python tests/browser_together.py` 통과. Chromium에서 구분선 10px을 제외한 너비와 회전을 검증했습니다. iPad 실기기는 확인하지 않았습니다.

## 기본 펜 색상 수정
- 라이트에서는 검정, 다크에서는 흰색으로 팔레트와 기본 펜 획을 표시하며 기존 윤곽 효과를 제거했습니다.
- `node tests/flows.mjs`, `python tests/browser_scratchpad.py`, `python tests/browser_together.py` 통과. Chromium에서 확인했으며 iPad 실기기는 확인하지 않았습니다.

## 과목별 학습 기록과 이어하기
- 선택한 문제은행에서 일반 학습을 과목별로 묶어 누적 진도와 과목별 마지막 위치를 표시합니다. 미완료 기록을 우선하며 채점하지 않은 답과 해설 읽기도 보존합니다. 과거 기록과 풀이 내역 없는 기록은 접어 둡니다.
- 새 섞어풀기와 모의시험은 개별 표시합니다. 이전 버전에서 저장하지 않은 섞어풀기·해설 읽기 여부는 복원할 수 없어 기존 위치와 답안을 이용합니다. 저장된 원본 기록은 삭제하지 않습니다.
- `node tests/flows.mjs`, `python tests/browser_history.py`, `python tests/browser_learning.py`, `python tests/browser_mixed.py`, `python tests/browser_inline.py` 통과. Chromium에서 중복 문항 진도, 과목별 위치 복원, 빈 기록 접기, 해설 열람 재개를 확인했습니다. 실기기 테스트는 남았습니다.

## 손가락 필기
- 필기 도구에서 손가락 필기를 켜거나 끌 수 있습니다. 기본은 꺼짐이며 선택은 브라우저에 저장됩니다. 켜면 손바닥 접촉도 획으로 입력될 수 있습니다.
- `node tests/flows.mjs`, `python tests/browser_scratchpad.py`, `python tests/browser_together.py`, `python tests/browser_history.py`, `python tests/browser_mixed.py` 통과. Chromium 터치 에뮬레이션에서 390px 필기, 지우개, 두 손가락 탭, 입력 차단을 검증했습니다. iPhone과 폴드7 실기기는 확인하지 않았습니다.

## 공학용 계산기
- 학습 및 모의시험 상단에서 공학용 계산기를 열고 제목을 끌어 이동하거나 오른쪽 아래 손잡이로 크기를 바꿀 수 있습니다. 계산식과 최근 30개 결과는 현재 탭 메모리에만 보관합니다.
- 사칙연산, 괄호, 거듭제곱, 제곱근, 삼각함수·역함수, DEG/RAD, 상용·자연로그, 복소수, 극좌표, ENG, 분수 표시, Ans를 지원합니다. 분수 표시는 실수 근사에 기반하며 분모가 10만을 넘으면 소수로 표시합니다.
- Complex.js 2.4.3을 MIT 라이선스와 함께 app/vendor에 포함합니다. 오프라인 캐시에 계산기와 라이브러리를 추가했습니다.
- `node tests/flows.mjs`, `python tests/browser_calculator.py`, `python tests/browser_fullscreen.py`, `python tests/browser_together.py`, `python tests/browser_scratchpad.py` 통과. Chromium에서 수식, 기록, 키보드 격리, 창 이동과 크기 조절 및 회전을 확인했습니다. 실제 iPad에서 터치 확인은 남았습니다.

## 은색 수식 입력 계산기
- 은색 fx-570ES PLUS를 참고한 CBT 계산기입니다. 키패드와 방향키로 분수, 지수, 제곱근, 정적분을 입력하며 S⇔D로 분수와 소수를 전환합니다. MODE에서 각도 및 직교형·극좌표를 선택합니다.
- 정적분은 실수 구간의 매끄러운 함수를 위한 수치 근사입니다. 분수 표시는 근삿값에서 유리수를 추정합니다. 실물의 통계·행렬·방정식 모드와 모든 보조키를 구현하지는 않았습니다.
- MathLive 0.104.2 및 동봉된 KaTeX 글꼴을 앱에 포함해 오프라인으로 제공합니다. 라이선스는 app/vendor에 있습니다.
- `node tests/flows.mjs`, `python tests/browser_calculator.py`, `python tests/browser_fullscreen.py`, `python tests/browser_scratchpad.py`, `python tests/browser_together.py` 통과. Chromium에서 라디안 sin(X) 적분(0~π/3), 분수 합산, 키 입력 격리, 이동, 크기 변경, 오프라인 재실행을 확인했습니다. 실기기 검증은 남았습니다.

## 계산기 키 기호와 외형
- 참고 사진에 맞춰 분수, 적분, 루트, 거듭제곱, 로그, 나눗셈 키를 벡터 도형으로 바꾸고 REPLAY 방향키와 키 위 표기, 결과 위치를 조정했습니다. 일부 보조 표기는 외형 재현용입니다. 실물의 모든 모드를 지원하지 않습니다.
- `node tests/flows.mjs`, `python tests/browser_calculator.py` 통과. Chromium에서 키 기호, 분수, 정적분, 창 조절과 오프라인 실행을 확인했습니다. 실제 iPad 확인은 남았습니다.
