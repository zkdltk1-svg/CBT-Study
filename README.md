# 자격증 기출 CBT

> **개발 인수인계 기준 (2026-11-25):** CBT 앱과 V2, V3~V3.6 분석기가 있습니다. 최신 시각 분석 검토는 103문항 중 58건 REVIEWED_PASS, 45건 NEEDS_FIX이며 AUTO_PASS는 0건입니다. 별도 직접 제작 트랙은 2025-02-07 제1회 80문항만 검증 완료했고 전체 교재 제작은 미완료입니다. 다음 직접 제작 원본은 `210028.jpg`이며 2025-05-21 제2회 표제가 확인됐지만 아직 제작·검증하지 않았습니다. 상태를 완료로 간주하지 마세요. [AGENTS.md](AGENTS.md), [V3.6 개발 상태](V3.6-DEVELOPMENT-STATUS.md), [103문항 검토](V3.6-100-QUESTION-REVIEW.md), [BANK-PROGRESS.json](BANK-PROGRESS.json)을 먼저 읽으세요.

> **데이터 경계:** 학습 앱의 기존 동작과 브라우저 학습 기록을 보존합니다. 원본 교재와 파생 문제 이미지는 `private/`에 두며 Git에 올리지 않습니다. 로컬 LLM, Ollama 및 외부 LLM API는 이 프로젝트의 개발·실행에 사용하지 않습니다.

V2 개발 확장 실행법과 현재 제한은 [V2 실행 안내](USER-GUIDE-V2.md), [개발 상태](DEVELOPMENT-STATUS.md), [정확도 보고서](V2-ACCURACY-REPORT.md)를 확인하세요. 고정밀 전권 자동 승인 목표는 아직 미달이며 기존 검증 문제은행은 유지됩니다.

## Windows에서 바로 시작

1. 소스 ZIP을 사용할 경우 먼저 압축을 풉니다. 기존 프로젝트를 사용할 때는 프로젝트 폴더에서 바로 실행합니다. Windows용 Python 3.11 이상과 기본 설치 구성인 Tcl/Tk가 필요합니다.
2. **Start-CBT.cmd**를 더블클릭합니다. 열린 브라우저에서 **예제 가져오기 → 추가 확인 → 학습 시작**을 선택합니다. Chrome 또는 Edge 주소는 `http://127.0.0.1:8765/`입니다. 항상 같은 주소와 브라우저 프로필을 사용하세요.
3. 실제 학습은 **문제은행 가져오기**를 누르고 개인 ZIP을 고릅니다. 이번에 대조한 문제은행은 원래 프로젝트의 `private/work/choice.zip`(필기 4문항), `private/work/written.zip`(실기 1문항)입니다. 소스 배포 ZIP에는 직접 만든 전기 기초 예제 3개만 들어 있습니다.
4. 변환기는 **Start-Converter.cmd**로 실행합니다. 이 노트북에서는 설치되어 있는 Python 및 PDFium을 재사용할 수 있습니다. 다른 PC에서는 첫 실행이 가상환경에 의존성을 설치합니다. 이후 처리에는 인터넷 연결이 필요하지 않습니다.

수동 설치와 실행은 프로젝트 폴더의 PowerShell에서 다음과 같습니다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe converter.py
```

학습 서버만 실행하려면 `py -3 serve.py`입니다. Python 명령이 `python`인 환경에서는 `py -3` 자리에 `python`을 사용합니다. 서버는 학습 앱 폴더만 제공합니다. 콘솔에서 Ctrl+C를 누르면 종료합니다.

## 폴드7과 아이패드에서 시작

HTTPS 정적 호스팅에 **app 폴더의 내용만** 배포합니다. 예를 들어 Cloudflare Pages의 **Direct Upload**에서 app 폴더를 선택하고 배포된 HTTPS 주소를 엽니다. index.html이 사이트 첫 화면에 있어야 합니다. 주소는 배포 계정에서 발급됩니다. 교재 PDF, private 폴더, 문제은행 ZIP 및 백업은 업로드 대상에서 제외합니다.

- 폴드7은 Chrome에서 배포 주소를 열고 브라우저 메뉴의 앱 설치 또는 홈 화면 추가를 선택합니다.
- 아이패드는 Safari의 공유 메뉴에서 **홈 화면에 추가 → 웹 앱으로 열기**를 선택합니다.
- 두 기기 모두 홈 화면 아이콘으로 다시 연 뒤 문제은행 ZIP을 파일 앱에서 가져옵니다. **오프라인 앱 준비 완료**와 ZIP의 **처리 완료**를 각각 확인합니다. 처음 받은 문제를 한 번 열어 이미지가 보이는지 확인합니다.
- 이후에는 각 기기에 저장된 문제은행으로 학습합니다. 노트북과 상시 연결할 필요가 없습니다. 모바일 기기의 localhost는 그 모바일 기기를 가리킵니다.

공식 안내 [Cloudflare Pages Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/) · [iPad 홈 화면 웹 앱](https://support.apple.com/guide/ipad/ipad8f1f7a29/ipados)

## PDF를 문제은행으로 변환

1. `private/input`에 원본 PDF를 복사합니다. **PDF 열기**로 파일을 고르면 작업 식별자를 만들고 `private/work`에 JSON 작업 파일을 저장합니다. 기존 작업을 고치려면 반드시 **이어서 작업**으로 엽니다. 새로운 PDF 열기는 별개의 문제은행을 만듭니다.
2. 이번 교재는 **이어서 작업 → choice.json 또는 written.json**으로 시작할 수 있습니다. 목록에서 문항을 선택하면 해당 쪽이 열립니다. 녹색은 문제, 주황색은 해설 영역입니다. **현재 문항 추출 미리보기**에서 두 영역을 따로 봅니다.
3. 자격증, 연도, 회차, 과목과 한 회차 내 페이지 범위를 입력합니다. 필기 기출 본문은 2단, 실기 기출은 1단으로 시작하세요. 한 페이지에서 과목이 바뀌면 해당 문항의 과목을 수정합니다. 책 쪽수는 인쇄된 값을 그대로 입력합니다.
4. **범위 자동 탐지**는 위치가 있는 PDF 텍스트를 먼저 검사합니다. 스캔에는 Windows PowerShell 5.1과 한국어 OCR을 사용합니다. 한국어 OCR이 없는 PC는 Windows 언어 옵션에서 한국어 광학 문자 인식을 설치합니다. OCR 텍스트는 검색 보조 자료입니다. 추출 이미지는 원본 페이지를 렌더링해 만듭니다.
5. 자동 탐지 결과 중 불확실한 후보는 **검토 대기만**으로 모아 봅니다. 탐지 결과가 없는 쪽은 **탐지되지 않은 페이지 확인**에서 열 수 있습니다. 기존 승인 문항의 해설 시작 표시를 같은 책의 탐지에 재사용합니다. 학습용 원문 경계가 확실한 텍스트 문항에만 자동 승인 조건을 적용합니다. 이번 두 스캔 교재는 숫자·동그라미·회차가 OCR에서 잘못 읽힐 수 있어 원문 확인이 필요합니다.
6. 원본 미리보기 아래의 동작을 **새 문제 / 문제 영역 교체 / 문제 이어 붙이기 / 해설 영역 교체 / 해설 이어 붙이기** 중에서 고른 뒤 마우스로 사각형을 그립니다. 다음 페이지로 이동해 같은 문항에 영역을 추가할 수 있습니다. 같은 위치가 여러 쪽에 반복되면 **현재 문항 좌표 규칙을 범위에 반복**을 누릅니다. 복제본의 정답은 미확정으로 돌아갑니다.
7. 원문 정답이 있는 쪽을 해설 이미지에 포함하고 정답 방식과 출처 PDF 쪽을 입력합니다. 객관식 복수 정답은 인정되는 번호 중 하나를 선택하면 정답입니다. 모두 정답은 응답한 보기에 점수를 주며, 정답 없음은 모의시험 출제에서 제외됩니다. 서술형과 계산형은 **자기 채점**을 선택합니다. 문항마다 답과 출처를 확인한 뒤 **원문 대조 완료 · 사용 가능**을 누릅니다.
8. 별도 정답표는 원문을 확인해 CSV로 정리한 경우 **정답표 CSV 연결**을 사용합니다. UTF-8 CSV 열은 아래와 같습니다. 같은 자격증·연도·회차·과목·번호가 정확히 하나일 때만 후보를 연결합니다. 원본 PDF와 같은 페이지 체계에서 page를 지정합니다. 별도 PDF 간 자동 연결은 지원 범위 밖입니다.

```csv
certificate,year,round,subject,number,kind,ids,page
전기 기초,예제,연습,회로 기초,1,single,2,1
```

`kind`는 single, multiple, all, none, self, unknown입니다. 복수 번호는 `2|4`처럼 입력합니다. 정답표에서 연결한 값도 확인 전에는 출제하지 않습니다.

9. 페이지별 탐지 결과가 저장됩니다. 중단 버튼은 현재 페이지가 끝난 뒤 멈춥니다. **이어서 작업**에서 저장한 JSON을 선택합니다. **문제은행 ZIP**으로 내보낼 때 같은 작업의 은행 ID와 문항 ID를 유지하고 버전을 올립니다. 240 MB 이하로 회차 또는 과목별 관리가 적합합니다. 대용량 변환은 페이지 단위입니다. 일괄 ZIP 생성은 끝날 때까지 기다리세요.
10. ZIP에 JSON, SHA-256, 문제 PNG, 해설 PNG가 들어 있습니다. 검토 사유가 남은 문항은 앱에서 풀기에 나오지 않습니다. 연속 번호의 중간 누락, 동일 분류 안의 중복, 선택지 및 정답 번호 범위, 작은 영역, 문제·해설 겹침을 검사합니다. 이미지 내부의 글자가 미세하게 잘린 경우나 책의 첫·끝 문항 누락은 원문 대조가 필요합니다.

## 풀이와 백업

- 은행을 고르고 연도·회차·과목, 검색, 복습 범위와 순서를 설정합니다. 숫자키는 답 선택, 좌우 방향키는 이동입니다. 메모·답안 입력 중에는 단축키가 적용되지 않습니다. 선택지 순서는 원문 순서를 유지합니다.
- 학습 중 정답을 확인하면 해설을 볼 수 있습니다. 자기 채점 문항은 답안을 적고 원문을 확인한 다음 직접 정답·오답을 선택합니다. 모의시험은 사용 가능한 객관식만 출제하며 제출 이후 결과를 표시합니다.
- 모의시험은 마감 시각을 저장합니다. 앱을 닫아도 시간이 지나고, 다음 실행 때 만료된 시험을 제출합니다. 시계는 기기의 시스템 시간을 기준으로 합니다.
- 문항을 수정하면 원래 프로젝트에서 새 버전 ZIP을 내보내세요. 시험은 당시 문제은행 버전과 문항 개정·정답 사본을 보존합니다. 공식 기준은 미등록입니다. `app/exam-rules.js`에서 이름, 수, 시간, 배점, 전체 및 과목별 기준을 별도로 설정할 수 있습니다.
- **전체 백업**은 문제 이미지, 모든 은행 버전, 풀이, 메모와 북마크를 포함합니다. 다른 기기에 처음 옮길 때 적합합니다. **학습 기록 백업**은 사진을 제외하므로 대상 기기에 해당 문제은행 버전들을 먼저 넣으세요.
- 백업 JSON을 대상 기기에 복사하고 **백업 복원**을 선택합니다. 추가·중복·충돌을 확인합니다. 동일 기록은 건너뛰고, 서로 다른 기록은 교체 여부를 묻습니다. 같은 은행 버전의 내용이 다르면 원본 작업에서 버전을 올려야 합니다. 저장 공간 부족 시 브라우저 데이터를 지우기 전 전체 백업 파일을 먼저 확보하세요.
- 마지막 백업 시각은 앱이 다운로드용 파일을 생성한 시각입니다. 브라우저의 다운로드 또는 파일 앱에서 실제 파일도 확인하세요. 사이트 데이터 삭제, 다른 브라우저 프로필, 배포 주소 변경은 저장소에 영향을 줍니다.

## 구성과 확장

학습 앱은 HTML, CSS 및 자바스크립트로 만든 반응형 PWA입니다. 빌드 단계와 CDN 의존성을 줄이기 위해 React/Vite를 생략했습니다. IndexedDB 트랜잭션 완료 후 변경을 반영하며 다른 탭의 변경과 충돌하면 재시도를 안내합니다. Service Worker는 앱 셸과 직접 작성한 예제를 캐시합니다. 교재 이미지는 각 기기 IndexedDB에 저장합니다. 업데이트 배포 시 sw.js의 캐시 버전도 올립니다.

변환기는 Python, Tkinter, pypdfium2와 Pillow를 사용합니다. 이 환경에서 확인한 패키지는 pypdfium2 5.13.0과 기본 런타임 Pillow 13.0.0입니다. pypdfium2의 래퍼는 Apache-2.0 또는 BSD-3-Clause를 제공하고 PDFium에는 별도의 고지가 있습니다. Pillow의 현재 공개 배포 라이선스 표기는 MIT-CMU입니다. 외부 바이너리를 이 소스 ZIP에 재포장하지 않습니다. [pypdfium2 배포 정보](https://pypi.org/project/pypdfium2/) · [Pillow 배포 정보](https://pypi.org/project/Pillow/)

2차 확장은 사용자 인증 및 서버 저장소를 선택한 뒤 진행합니다. 은행·문항·풀이 ID와 개정 번호를 중복 방지 키로 재사용하고, 오프라인 변경 큐, 서버 버전, 충돌 처리, 사용자별 접근 제한과 삭제 정책을 추가하는 구조입니다. 현재 기기 간 이동 방법은 백업 파일입니다.

## 검증과 제한사항

[검증 기록](VERIFICATION.md)에 실제 교재 표본, 실행한 검사 및 아직 확인하지 못한 항목을 기록했습니다.

이번 업로드의 테스트 로그와 검토용 JSON 증거는 [결과 ZIP](artifacts/CBT-Study-test-results-2026-11-25.zip)에 있습니다. 이 묶음은 private 폴더 전체가 아니며 교재 원본, 문제은행 ZIP, 이미지, OCR 캐시는 포함하지 않습니다. 전체 개발 상태와 재개 범위는 V3.6 보고서를 참조하세요.

## 개발 재개 (Windows)

이 저장소는 정적 PWA와 Python 변환기/분석 도구로 구성되며 npm 빌드 단계는 없습니다. Python 3.11 이상(Tcl/Tk 포함)과 Node.js 20 이상이 필요합니다. Node는 앱 컨트롤러 회귀 검사에만 사용합니다. 현재 검증 호스트는 Python 3.12.10과 Node.js 24.22.3입니다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-v2-optional.txt
```

브라우저 자동 검사를 실행할 때만 Playwright를 추가 설치하고 Chromium을 준비합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install "playwright>=1.50,<2"
.\.venv\Scripts\python.exe -m playwright install chromium
```

학습 앱은 `Start-CBT.cmd` 또는 `py -3 serve.py`, 변환기는 `Start-Converter.cmd` 또는 `.venv` Python으로 `converter.py`를 실행합니다. 전체 단위/회귀 검사는 다음과 같습니다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_v*.py' -v
node tests/flows.mjs
```

V3.2 비교를 재현하려면 `private/` 데이터 복원 후 아래 명령을 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m v3.compare_numbers private/v3/v32-holdout-number-truth.json private/v3/visual-352-390-holdout/results.json --first 352 --last 390 --exclude 381
```

이 체크아웃에 `private/` 원본 데이터나 교재는 포함되지 않습니다. 필요한 파일은 [로컬 데이터 복원 안내](LOCAL-DATA-RESTORE.md)를 따르고 원본 교재는 별도로 복사하세요. 기존 학습 기록은 앱이 실행된 기존 브라우저의 전체 백업 기능으로 이동합니다. 이 저장소 ZIP만으로 IndexedDB 학습 기록이 이전되지는 않습니다.

### 프로그램 구조

| 경로 | 역할 |
|---|---|
| `app/` | 설치 가능한 오프라인 CBT PWA, IndexedDB 저장 및 ZIP 가져오기/내보내기 |
| `bank.py`, `converter.py`, `ocr*.ps1`, `launch_converter.py` | 수동 영역 편집과 PDF/OCR 변환기 |
| `v2/` | PDF 분석·프로파일·후보 생성·검증·보고서 도구 |
| `v3/` | 교재 페이지 조사, 시각 번호 후보 및 페이지 연결 분석 도구 |
| `tests/` | V2/V3 단위·회귀 및 앱 브라우저 테스트 |
| `requirements*.txt` | 기본/선택 Python 패키지 |
| `Start-*.cmd`, `Install-Converter.cmd` | Windows 시작 및 설치 진입점 |
| `private/` | 로컬 전용 원본, 작업, 캐시, 프로파일, 결과물; Git 제외 |

### 문제은행 파일 형식

앱은 ZIP 안의 `bank.json`, `bank.sha256`, `images/`, `explanations/`을 읽습니다. `bank.json`은 UTF-8 JSON, 현재 규격은 `format: 1`이며 은행 `id`/`version`, 문항 배열, 각 PNG 경로의 SHA-256 `hashes`를 포함합니다. 문제 이미지 배열 `images`와 해설 배열 `explanations`는 조각 순서를 보존합니다. `answer.kind`는 `single`, `multiple`, `all`, `none`, `self`, `unknown`을 사용합니다. `bank.sha256`에는 `bank.json` 원문 바이트의 SHA-256 64자리 hex 값이 들어갑니다. 앱은 JSON 해시와 모든 이미지 해시를 확인한 뒤 가져옵니다. 작은 합성 예제 규격은 `app/sample.zip`에서 볼 수 있습니다.

## 검증 기준과 재개 순서

2026-11-25 이번 업로드 전 실행 결과는 Python 55개 통과, Node 앱 컨트롤러 회귀 통과, `pip check` 통과입니다. 실제 브라우저 검사는 이번 환경에서 Playwright를 찾지 못해 재실행하지 않았습니다. 과거 격리 Chrome 결과는 각 개발 보고서의 범위만 참조하세요. V3.2 번호 표본 108/108은 번호만 확인한 결과이며 답·해설·문항 전체 정확도나 자동 승인 근거가 아닙니다. V3.6의 103문항 비맹검 원본 대조는 REVIEWED_PASS 58, NEEDS_FIX 45로 기록됐고 AUTO_PASS는 0입니다. 직접 제작 트랙의 첫 회차 80/80은 별도 수동 원문 검토 결과입니다.

다음 순서로 작업을 이어갑니다.

1. `AGENTS.md`, `BANK-RULES.md`, `BANK-PROGRESS.json`, `BANK-VERIFICATION.md`, `V3.2-DEVELOPMENT-STATUS.md`를 읽습니다.
2. 원본 교재를 `private/input/` 아래에 별도 복사하고 SHA-256을 확인합니다. `private/` 전체 복원은 ZIP manifest와 [복원 안내](LOCAL-DATA-RESTORE.md)를 따릅니다.
3. 직접 제작 트랙에서는 인쇄된 날짜/회차를 먼저 확인한 뒤 `210028.jpg`부터 최대 10~20쪽 단위로 검토합니다. 기존 검증 80문항은 다시 분석하지 않습니다.
4. 실행한 검사와 새로 확인한 범위만 상태 보고서에 기록합니다. 검증되지 않은 범위를 완료로 표시하거나 기준 점수만으로 자동 승인하지 않습니다.

