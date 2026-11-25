# 로컬 데이터 복원 안내

GitHub 저장소에는 저작권 자료, 생성 은행, OCR 캐시 및 작업 데이터가 없습니다. 별도로 전달한 `CBT-Study-local-transfer-2026-11-25.zip`은 민감/저작권 데이터가 포함될 수 있는 로컬 전용 파일이며 GitHub에 올리지 마세요.

예외로 GitHub에는 재실행 테스트 로그와 선택된 V3 평가 JSON만 담은 `artifacts/CBT-Study-test-results-2026-11-25.zip`이 있습니다. SHA-256: `5578ff8d8ccde751307e707bedc52368da1c523149e0cee8bf5710a7f3250b64`. 여기에는 private 폴더 전체, 원본 이미지, 문제은행 ZIP, OCR 캐시가 없습니다.

최종 이전 ZIP SHA-256: `7d289270bc85214863bac9c02332c3ffcf0770c02136db4f172d05e08031f673` (88,386,803 bytes).

## 복원

1. Git 저장소를 다른 노트북에 clone합니다.
2. 이전 ZIP을 프로젝트 루트에 압축 해제해 `private/...` 상대 경로를 복원합니다. 기존 `private/`가 있으면 먼저 다른 위치에 보존하고 덮어쓰기 전에 파일을 비교합니다.
3. 원본 PDF/JPG 교재는 ZIP에 포함하지 않았습니다. 권한이 있는 원본을 별도로 `private/input/` 아래에 복사하고 파일 수/해시를 기존 `source-inventory.json`과 대조합니다.
4. Python 가상환경은 복사하지 않습니다. `AGENTS.md` 설치 절차로 새 `.venv`를 만듭니다.
5. 학습 기록은 문제은행 ZIP과도 별도입니다. 기존 기기의 앱에서 전체 백업을 만들고 대상 앱에서 복원합니다. 원래 기기의 브라우저 기록은 백업 확인 전 삭제하지 않습니다.

## 인수인계 ZIP 구성

- `private/v3/verified-digit-training/`, `marker-training-v3/`: 로컬 검토용 번호/정답/해설 표식 템플릿과 manifest.
- `private/v3/profile-draft-322-336/`: 비활성 프로파일 초안 및 후보 템플릿. 자동 승인용 아님.
- `private/v3/v32-holdout-number-truth.json`, `v32-holdout-number-evaluation.json`: 번호만 평가한 108개 독립 기준과 측정 결과. 답/해설/문항 영역 검증이 아님.
- `private/v3/continuations-352-390.json`, `private/v3/visual-352-390-holdout/results.json`: 검토 상태 페이지 연결 후보와 재현용 시각 분석 JSON 결과.
- `private/v3/v33-*`~`v37-*` 중 선택된 JSON 진행/평가 결과: V3.3~V3.7 분석 체크포인트 및 재개 자료. 원본 페이지 이미지와 전체 디버그 이미지 폴더는 복사하지 않았습니다.
- `private/v3/v35-reviewed-23-v2.zip`, `v36-reviewed-3.zip`, `v36-reviewed-independent-5.zip`, `v37-2021-reviewed-single.zip`, `v37-2022-reviewed-single.zip`: 원본 대조를 거친 로컬 전용 개발 표본 ZIP. 모두 REVIEWED_PASS이며 자동 승인 결과가 아닙니다.
- `private/v2/05a154071e74444c/`, `private/v2/45df50e97aa2108f/`: 재개에 유용한 프로젝트/프로파일/평가 상태 및 OCR DB 캐시. 두 경로는 서로 다른 교재 프로젝트입니다.
- `private/banks/2025-02-07-full/`: 원문 검토된 80문항 ZIP 및 재현/검증 manifest와 보고서. 동일 ZIP을 포함하며 이 회차 외의 교재 전체를 뜻하지 않습니다.
- `private/work/direct-bank/`: 로컬 수동 제작/QA 스크립트와 진행 중인 작업 자료. 원본 해상도 교재 JPG는 포함하지 않습니다.

원본 페이지 JPG/PDF와 별도 PNG 검증 이미지, 대형 개발 시각화 출력은 ZIP에 반복해 넣지 않았습니다. 검토 표본 ZIP 내부의 문제 이미지는 해당 개발 결과를 보존하기 위해 포함됩니다. `.venv`, 설치 라이브러리, 백업 복제본, Tesseract 바이너리도 포함되지 않습니다.

## 재생성 비용

| 데이터 | 재생성 비용 | 권장 처리 |
|---|---|---|
| V3 검증 숫자/표식 템플릿, profile draft | 높음: 원본에서 다시 고르고 좌표/검토 이력을 복원해야 함 | ZIP에 포함; 활성 검증 상태로 승격하지 않음 |
| 108개 번호 기준과 V3.2 요약 결과 | 높음: 원본 번호 띠를 독립적으로 다시 대조해야 함 | ZIP에 포함; 번호 전용 제한을 유지 |
| V2 프로젝트/프로파일/평가 파일과 SQLite OCR 캐시 | 높음: 다수 페이지 재분석/OCR이 필요할 수 있음 | ZIP에 포함; 원본 해시/경로를 새 환경에서 확인 |
| 첫 회차 80문항 ZIP 및 manifest | 매우 높음: 수동 좌표 및 전체 원문/앱 확인이 필요 | ZIP에 포함; 재생성 전 원본을 별도 복사 |
| V3 렌더 결과·contact sheet | 중간~낮음: 설치 의존성으로 다시 분석 가능 | ZIP에서 제외; 원본이 있을 때 필요분만 재생성 |
| 원본 PDF/JPG, `private/tools`, 브라우저 학습 기록 | 복원 방법이 다름 | 원본은 별도 로컬 복사, 학습 기록은 앱 전체 백업, 설치 도구는 공식 출처에서 재설치 |

상대 경로를 유지해야 합니다. 프로젝트 입력 경로가 달라졌으면 V2 `project.json`의 원본 파일 경로를 새 환경에 맞게 다시 지정하고 원본 SHA-256 일치를 먼저 확인하세요. `BANK-PROGRESS.json`의 재개 번호는 `210028.jpg`입니다.
