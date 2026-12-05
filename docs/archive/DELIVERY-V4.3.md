# CBT 학습 앱과 V4.3 분석 도구 사용 안내

## 학습 시작

1. 압축을 푼 다음 `Start-CBT.cmd`를 실행합니다. Windows와 Python 3.11 이상이 필요합니다.
2. 앱에서 **문제은행 가져오기**를 선택하고 **통합 전권 ZIP**(`소방설비기사-필기-7개년-전권-1680.zip`, 1,680문항 1회 일괄 불러오기) 또는 `문제은행` 폴더의 회차별 ZIP(복수 선택 가능)을 가져옵니다. 바깥쪽 전달 묶음 ZIP이 아닌 문제은행 ZIP을 선택하세요.
3. 기존 학습 기록을 사용하려면 기존과 같은 컴퓨터, 브라우저 프로필 및 `http://127.0.0.1:8765/` 주소를 사용합니다. 기록은 이 ZIP에 들어 있지 않습니다. 앱의 백업 기능으로 별도 보관할 수 있습니다.

**2019~2025년 7개년 필기 기출 21개 회차 전체(총 1,680문항)**가 포함되어 있습니다. 모든 문항은 원본 대조 및 격리 앱 검증을 거친 문항이며, 완전 자동 승인(`AUTO_PASS`) 문항은 0개입니다. 별도 실기 교재는 포함되지 않습니다.

## 이미지 분석 도구

`v3/`에 V4.3까지의 분석 알고리즘이 포함되어 있습니다. `Start-Converter.cmd`를 인수 없이 실행하면 기존 변환기가 열립니다. `--v3-batch` 인수를 붙이면 같은 런처에서 V3 배치 후보 생성 파이프라인을 실행할 수 있습니다. 문항별 좌표 입력 없이 중간 해설 연결 검사도 호출됩니다. V3 전용 GUI는 아니며 출력은 REVIEW 후보입니다. 최초 대상 교재 외 정확도는 검증되지 않았습니다. 정확한 실행 명령과 회귀 범위는 [해설 연결 회귀 보고서](V4.3-CONTINUATION-REGRESSION.md)를 참고하세요.

Windows PowerShell에서 이 폴더를 열고 필요한 패키지를 설치한 뒤 실행합니다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-v2-optional.txt
.\.venv\Scripts\python.exe -m v3.survey --help
.\.venv\Scripts\python.exe -m v3.book_pipeline --help
```

설치에는 패키지 다운로드가 필요할 수 있습니다. 책 원본과 OCR 캐시, 사용자 학습 기록은 전달 ZIP에 포함되지 않습니다. 기존 전권 후보를 그대로 재개하려면 별도로 보관된 원본 프로젝트의 `private/` 작업 자료가 필요합니다. 자세한 개발 상태는 `V4.3-DEVELOPMENT-STATUS.md`를 참고하세요.
