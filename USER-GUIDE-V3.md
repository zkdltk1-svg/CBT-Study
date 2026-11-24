# V3 시험 실행 안내

V3는 개발 중인 분석 도구입니다. 결과는 모두 보류이며 학습용 문제은행으로 사용할 수 없습니다. 기존 실행기와 V2는 변경하지 않았습니다.

프로젝트 폴더에서 PowerShell로 다음을 실행합니다. 출력 경로는 비어 있어야 하며 원본 이미지 폴더 안에 만들 수 없습니다.

```powershell
.\.venv\Scripts\python.exe -m v3.survey '이미지 폴더 경로' 'private/v3/새 결과 폴더' --start 1 --count 20 --ocr
```

입력은 이미지 폴더, 이미지 ZIP 또는 PDF입니다. `--ocr`를 빼면 페이지 레이아웃만 분석합니다. `survey.json`에 후보와 보류 사유, `debug-*.png`에 분석 영역이 저장됩니다. 파란 선은 단 경계 후보, 빨간색은 문제 영역 후보, 초록색은 해설 영역 후보이며 실제 정답이나 완전한 경계를 의미하지 않습니다. 현재 PDF는 페이지를 렌더링하고 텍스트 레이어를 활용하지 않습니다. Windows OCR과 프로젝트의 OpenCV, NumPy, Pillow, PDFium이 필요합니다.

이미지 폴더의 조사 결과로 비활성 프로파일 초안을 만들려면 다음을 실행합니다. 현재는 최초 대상인 찐합격 필기 교재만을 위한 개발 기능입니다.

```powershell
.\.venv\Scripts\python.exe -m v3.profile 'private/v3/새 결과 폴더/survey.json' 'private/v3/새 프로파일 폴더'
```

템플릿 후보는 OCR 오인식과 잘못된 잘림을 포함할 수 있습니다. 독립 검증과 활성화 기능은 아직 구현되지 않았습니다.
