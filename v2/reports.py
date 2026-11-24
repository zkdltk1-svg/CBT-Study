"""Generate honest reports from job artifacts. Missing measurements stay unverified."""
import collections
import json
import statistics
from pathlib import Path
from bank import ROOT,save_json

def read(path,default=None):
    return json.loads(path.read_text(encoding='utf8')) if path.exists() else default

def pct(value):return '미검증' if value is None else f'{value*100:.2f}%'

def number(value,digits=2):return '미측정' if value is None else f'{value:.{digits}f}'

def write(name,lines):
    (ROOT/name).write_text('\n'.join(lines)+'\n',encoding='utf8')

def main():
    jobs=[]
    for folder in (ROOT/'private/v2').iterdir():
        if folder.is_dir() and (folder/'profile.json').exists():
            profile=read(folder/'profile.json');proj=read(folder/'project.json',{'questions':[]})
            jobs.append(dict(folder=folder,profile=profile,proj=proj,summary=read(folder/'validation.json',{}),
                warm=read(folder/'warm-status.json',{}),perf=read(folder/'performance.json',{}),banks=read(folder/'bank-index.json',[])))
    jobs.sort(key=lambda j:j['profile']['kind'])
    reference=next((read(j['folder']/'reference-evaluation.json') for j in jobs if (j['folder']/'reference-evaluation.json').exists()),None)
    trials=[read(j['folder']/'profile-candidate-trial.json') for j in jobs if (j['folder']/'profile-candidate-trial.json').exists()]
    browser=read(ROOT/'private/v2/browser-result.json',{});tests=read(ROOT/'private/v2/test-results.json',{})
    issues=collections.Counter()
    for job in jobs:
        for q in job['proj']['questions']:issues.update(q.get('validation',{}).get('issues',[]))
    accuracy=['# V2 정확도 보고서','',
        '상태: 목표 미달. 전체 자동 추출 후보는 학습용으로 확정하지 않았습니다. 목표 달성을 주장하지 않습니다.',
        '이번 실행은 전체 교재의 후보 추출·보류 ZIP 생성 및 제한된 기준 데이터 평가입니다. 전권 정답 검수가 아닙니다.','',
        '| 교재 | 전체 페이지 | 추출 후보 | 자동 승인 | 보류 | 승인율 | 전권 실제 문항 수 | ZIP 수 |',
        '|---|---:|---:|---:|---:|---:|---|---:|']
    for j in jobs:
        qs=j['proj']['questions'];approved=sum(q['status']=='ready' for q in qs)
        accuracy.append(f"| {j['profile']['title']} | {len(j['profile']['pages'])} | {len(qs)} | {approved} | {len(qs)-approved} | {pct(approved/len(qs) if qs else 0)} | 미검증 | {len(j['banks'])} |")
    accuracy+=['','원본 대조 표본 ZIP의 필기 4문항·실기 1문항은 기존 대조 영역을 재사용한 호환성 시험물입니다. 전권 자동 승인 건수에 합산하지 않습니다.',
        '전권 실제 문항 수가 확정되지 않아 전체 문항 대비 등록률·누락률은 산출할 수 없습니다. OCR 후보 수를 실제 문항 수로 대체하지 않았습니다.','',
        '## 기준 데이터와 평가 범위','',
        '- 기존 필기 80문항 중 템플릿 학습 페이지 328쪽의 4문항을 제외한 76문항으로 좌표·번호·정답을 비교했습니다.',
        '- 이 76문항은 기존 프로젝트의 원본 대조 기준 데이터입니다. 새로 100~200문항을 독립 검수한 결과로 간주하지 않습니다.',
        '- 이번 실행에서 원본 이미지를 직접 읽어 기록한 것은 필기 8문항·실기 4문항, 합계 12문항입니다. 템플릿 학습/제외 페이지의 9문항과 실기 별도 대조 3문항을 구분했습니다. 추가 답 표식 후보의 학습 페이지는 322·323·328쪽입니다.',
        '- 실기 100~200문항 기준 데이터 구축 및 독립 정확도 평가는 미완료입니다. 실기 별도 대조 3문항의 일부 회차 메타데이터도 미확정입니다.','']
    if reference:
        accuracy+=['| 필기 기준 평가 | 실측 | 목표 |','|---|---:|---:|',
            f"| 기준 문항 수 / 추출 후보 / 매칭 | {reference['referenceCount']} / {reference['candidateCount']} / {reference['matched']} | — |",
            f"| 문항 탐지 재현율 | {pct(reference['detectionRecall'])} | 99.5% |",
            f"| 문항 탐지 정밀도 | {pct(reference['detectionPrecision'])} | 99.5% |",
            f"| 정답 일치 / 전체 기준 문항 | {reference['answerCorrect']} / {reference['referenceCount']} ({pct(reference['answerAccuracyOverAllReference'])}) | 99.9% |",
            f"| 영역 IoU 0.95 이상 및 조각 수 일치 | {reference['regionCorrect']} / {reference['referenceCount']} | 99.5% 보존 목표와 구별 |",
            f"| 해설 조각·페이지·영역 일치 | {reference['explanationCorrect']} / {reference['referenceCount']} | 99.5% |",
            f"| 연도·회차·과목 정규화 후 모두 일치 | {reference['metadataCorrect']} / {reference['referenceCount']} | 각 99.5% |",
            f"| 연도 / 회차 / 과목 각각 일치 | {reference.get('yearCorrect','미측정')} / {reference.get('roundCorrect','미측정')} / {reference.get('subjectCorrect','미측정')} (분모 각각 {reference['referenceCount']}) | 각 99.5% |",
            f"| 자동 승인율 | {pct(reference['autoApprovalRate'])} | 95% |",'']
    accuracy+=['메타데이터 비교는 공백, 제1회/1회, 03월/3월의 표기만 정규화합니다. 전권 메타데이터 정확도, 이미지 내용 보존 정확도, 전권 정답 노출 건수는 미검증입니다. 영역 좌표 일치 점수와 픽셀 손상 여부는 다른 검사입니다.',
        '원본 PDF 변경은 백업 SHA-256 비교로 검사했습니다. 승인된 잘못된 중복 등록은 전권 자동 승인이 0건이므로 해당 경로에서 0건이며, 중복 탐지 정확도를 뜻하지 않습니다.','',
        '## 오류 및 불확실성 플래그','',
        '아래는 후보별 자동 플래그 건수입니다. 원본 대조로 확정한 실제 오류 건수가 아니며, 한 문항에 여러 플래그가 있습니다.','',
        '| 플래그 | 후보 수 |','|---|---:|']
    accuracy.extend(f'| {key} | {count} |' for key,count in sorted(issues.items()))
    accuracy+=['','## 자동 개선과 재처리','']
    for trial in trials:
        accuracy.append(f"- 별도 76문항에서 규칙 후보 전/후 정밀도 {pct(trial['before']['metrics']['detectionPrecision'])} → {pct(trial['after']['metrics']['detectionPrecision'])}. 재현율 {pct(trial['after']['metrics']['detectionRecall'])}. 적용 판정: {trial['action']}. 이 개선은 정답·이미지 완전성의 보증이 아닙니다.")
    pair_trials=[read(j['folder']/'answer-pair-trial.json') for j in jobs if (j['folder']/'answer-pair-trial.json').exists()]
    for trial in pair_trials:
        accuracy.append(f"- 추가 원본 답 표식 후보: 개발 검증 {trial['after']['referenceCount']}문항에서 정답 일치 {trial['before']['answerCorrect']} → {trial['after']['answerCorrect']}, 기존 정답 회귀 {trial['regressionCount']}건. 판정 {trial['reason']}; 적용 {trial['applied']}. 이 표본은 개발 중 규칙 판정용이며 최종 독립 정확도 평가가 아닙니다.")
    comparison=read(ROOT/'private/v2/ocr-comparison.json',{}).get('pages',[])
    compared={}
    for item in comparison:compared.setdefault((item['book'],item['page']),{})[item['engine']]=set(item['questions'])
    overlap=union=0
    for values in compared.values():
        if 'windows-ko' in values and 'tesseract' in values:
            overlap+=len(values['windows-ko']&values['tesseract']);union+=len(values['windows-ko']|values['tesseract'])
    accuracy+=['- 선택적 재처리 실제 시험: 알려진 실패 2문항. 승인 전환 0문항, 성공률 0%. 같은 프로파일에서 중단된 문항의 재실행이 반복되지 않음을 확인했습니다.',
        '- 전체 실행은 우선 기본 추출을 끝내기 위해 `run_registered`에서 정밀 재처리를 끈 기준 실행입니다. GUI 자동 변환과 단일 PDF CLI의 기본값은 선택적 재처리 사용입니다.',
        f'- 독립 엔진 Windows OCR/Tesseract의 6개 페이지 번호 집합 일치 지표는 교집합/합집합 {overlap}/{union} ({pct(overlap/union if union else None)})입니다. 원본 대조 정확도가 아닙니다. 두 엔진에서 원문 정답과 문항 소유권까지 비교 가능한 확정 정답은 0건이어서 정답 간 일치율은 산출하지 않았습니다. 빈 정답 배열을 일치로 계산하지 않습니다.',
        '- 실패 원인: 작은 인쇄 표식 누락, 동그라미 숫자 오인식, 글자/도형 경계 불완전, 문항 번호 누락, 과목·회차 문맥 전파의 불확실성, 소문항 유형 다양성.',
        '- 후속 과제: 보조 OCR의 원본 대조 표본 확대, 번호 앵커 누락 방지, 전권 회차/문항 기대 목록 구축, 정답표 및 페이지 연결의 독립 근거 검증.']
    write('V2-ACCURACY-REPORT.md',accuracy)
    performance=['# V2 성능 보고서','','전체 페이지를 사전 조사하고 페이지 단위로 렌더링·OCR·캐시 처리했습니다. 최종 이미지는 전처리하지 않은 원본 렌더에서 잘랐습니다.','',
        '| 교재 | 페이지 | OCR 캐시 실행 시간(초) | 해당 실행 평균(초/쪽) | 최종 추출/내보내기 실행(초) | 실행 평균(초/쪽) | 표본 최대 RAM(MiB) |',
        '|---|---:|---:|---:|---:|---:|---:|']
    for j in jobs:
        total=len(j['profile']['pages']);w=j['warm'];p=j['perf'];elapsed=w.get('elapsed')
        memory=p.get('peakSampledRAMBytes')
        performance.append(f"| {j['profile']['title']} | {total} | {number(elapsed)} | {number(elapsed/total if elapsed is not None else None,3)} | {number(p.get('elapsedSeconds'))} | {number(p.get('secondsPerPage'),3)} | {number(memory/1024**2 if memory is not None else None,1)} |")
    samples=[]
    samplefile=ROOT/'private/v2/resource-samples-host.jsonl'
    if samplefile.exists():
        for line in samplefile.read_text().splitlines():
            try:samples.append(json.loads(line))
            except json.JSONDecodeError:pass
    if samples:
        cpu_delta=0;seconds=0
        for one,two in zip(samples,samples[1:]):
            if one.get('pids') and one.get('pids')==two.get('pids') and set(one)>= {'cpuSeconds','time'} and 'cpuSeconds' in two:
                delta=two['cpuSeconds']-one['cpuSeconds']
                if delta>=0:cpu_delta+=delta;seconds+=two['time']-one['time']
        gpu=[s['gpuPercent'] for s in samples if 'gpuPercent' in s];vram=[s['vramMB'] for s in samples if 'vramMB' in s]
        performance+=['',f"외부 자원 표본 {len(samples)}개. 표본 구간 최대 합산 RAM {max(s.get('rssBytes',0) for s in samples)/1024**2:.1f} MiB. 동일 PID 집합 구간의 CPU 평균은 {number(100*cpu_delta/seconds if seconds else None,1)}% (코어 1개=100%, Python/OCR 자식 포함)입니다.",
            f"측정된 GPU 최대 사용률 {number(max(gpu) if gpu else None,0)}%, VRAM 최대 {number(max(vram) if vram else None,0)} MiB. 다른 시스템 작업이 포함될 수 있어 변환기 단독 사용량으로 단정하지 않습니다."]
    performance+=['','주의: 위 두 실행 시간은 별도 측정값이며 병렬 실행과 캐시 재사용이 있어 단순 합계가 전체 벽시계 시간이 아닙니다. OCR 실행은 소수 캐시 적중을 포함합니다. 최종 실행은 OCR 캐시를 재사용했습니다.',
        '성능 JSON 및 status.json에서 각 실행 시간을 확인할 수 있습니다. 외부 자원 표본은 첫 조사 시작부터의 전 구간을 덮지 않습니다.',
        '기본 샌드박스 자원 표본에서 자식 프로세스 정보가 누락되어 해당 수치는 사용하지 않았습니다. 위 합산 자원 지표는 별도 호스트 권한의 resource-samples-host.jsonl에서 계산했습니다. Ollama 서버 단독 RAM/CPU는 별도 측정하지 못했습니다.',
        'GPU OCR을 설치·평가하지 않았습니다. 4GB VRAM 환경에서 현재 OCR과 AI 요청은 순차 CPU 경로를 사용합니다. GPU 메모리 부족 주입 실험은 미검증입니다.',
        'Windows 한국어 OCR, Tesseract 5.4.0(tessdata_best kor+eng), PDFium을 실제 실행했습니다. PyMuPDF의 좌표/폰트/색상/벡터/이미지 근거를 캐시했고 OpenCV는 원본 표식 탐지와 OCR 복사본 전처리에 사용했습니다. PaddleOCR/PP-StructureV3는 미설치·미측정입니다.',
        '정확도를 낮춰 속도를 높이지 않았습니다. 오류 후보는 보류했으며, 숫자 신뢰도를 실측 정확도로 치환하지 않았습니다.']
    if comparison:
        performance+=['','## 독립 보조 OCR 비교','',
            '전체 변환 뒤 별도 6페이지를 폭 2700px의 OCR 복사본으로 비교했습니다. 아래 시간은 각 호출의 렌더·인식·후보 구조화 등을 포함한 벽시계 시간이며 캐시 적중 호출은 평균에서 제외합니다.','',
            '| 엔진 | 캐시 미사용 호출 | 평균 처리 시간(초/쪽) |','|---|---:|---:|']
        for name in ['windows-ko','tesseract']:
            cold=[r['seconds'] for r in comparison if r['engine']==name and not r.get('cacheHit',True)]
            performance.append(f"| {name} | {len(cold)} | {number(statistics.mean(cold) if cold else None,3)} |")
        performance+=['','독립 OCR 결과에서도 작은 답 표식과 번호 경계 오류가 남았습니다. Tesseract는 기본 엔진으로 바꾸지 않고 의심 영역의 보조 인식에 연결했습니다. 엔진별 독립 최대 RAM 및 GPU 처리 속도 비교는 미측정입니다.',
            'Tesseract는 시스템 설치 없이 private/tools/tesseract에 압축 해제했습니다. 설치 파일은 winget이 SHA-256을 검증했고 바이너리/모델 해시는 tesseract-installation.json에 기록했습니다. 모델은 [공식 tessdata_best 안내](https://tesseract-ocr.github.io/tessdoc/Data-Files.html)를 따라 준비했습니다. 교재 전송은 없었습니다.']
    write('V2-PERFORMANCE-REPORT.md',performance)
    status=['# DEVELOPMENT STATUS','','현재 상태: V2 개발 버전. 사용자 요청의 최종 고정밀 자동 문제은행 목표는 미완료입니다. 기존 학습 앱과 검증된 기존 문제은행은 계속 사용할 수 있습니다.','',
        '| Phase | 상태 | 근거와 남은 작업 |','|---|---|---|',
        '| 1 기존 프로젝트·교재 분석 | 1차 완료 | 소스·기존 검증·테스트·두 PDF 1,768쪽 조사, 전체 OCR 캐시. 전권 수동 원본 검수는 아님 |',
        '| 2 프로파일 자동 생성 | 부분 구현 | 전체 페이지 구조·대표 페이지·규칙·버전·이력. 출판사/판본 및 모든 페이지 종류의 확정 분류 미완료 |',
        '| 3 다중 PDF/OCR | 부분 구현 | PDFium/PyMuPDF/Windows OCR/OpenCV/Tesseract 실제 사용, 독립 OCR 6페이지 비교. Paddle/PP-Structure 및 보조 OCR 대규모 정확도 검증 미완료 |',
        '| 4 문항·정답·해설 | 부분 구현 | 좌표와 원본 이미지, 인쇄 정답 후보, 서술형·소문항·배점. 정답표 자동 연결 및 안전한 자동 페이지 연결 미완료 |',
        '| 5 품질 검증 | 부분 구현 | 치명 오류 승인 차단, 근거/점수/등급/보류 목록. 도형·수식 잘림과 전권 누락의 완전 검출 미완료 |',
        '| 6 자동 개선·재처리 | 부분 구현 | 독립 기준 문항 규칙 후보 비교·회귀 거부·버전 저장, 수정 후보, 제한된 영역 재처리/중단. 일반 교재 자율 규칙 생성 미완료 |',
        '| 7 Ollama | 기본 연동 시험 통과 | gemma4:e2b 설치/기능 확인, CPU JSON 요청, 스키마·근거 검사. 초기 응답 거부 후 시험 문장 및 실제 OCR 1표본 통과. 교재 전체 정확도는 미검증 |',
        '| 8 UI | 부분 구현 | 기존 CMD, PDF 선택·전체 자동 변환·진행·중단/재개·프로파일 편집/가져오기/내보내기. 다수 문항 일괄 수정/오류 유형별 UI 미완료 |',
        '| 9 전체 변환 | 결과 JSON 참조 | 전체 후보 추출과 보류 ZIP, 미확정 목록. 학습용 전권 자동 승인 은행 미완료 |',
        '| 10 정확도·성능 | 목표 미달 | 실측 수치는 정확도/성능 보고서. 필기·실기 각 100~200문항 독립 검증 미완료 |',
        '| 11 기존 앱 회귀 | 데스크톱 일부 통과 | 실제 Chrome, 기존 컨트롤러, Tk. 실물 폴드7/iPad 및 Safari·오프라인 설치 미검증 |',
        '| 12 보고서 | 현재 실측 기록 | 누락된 측정과 실패를 명시, 결과 JSON에서 재생성 가능 |','',
        '## 재개 위치','',
        '- `private/v2/<원본 SHA-256 앞 16자리>/project.json`, `profile.json`, `cache.sqlite`, `status.json`.',
        '- `banks/`의 전권 자동 추출 ZIP은 review 상태입니다. 현재 검증 통과 전권 학습 자료로 사용하지 마세요.',
        '- `source-verified-choice.zip`와 `source-verified-written.zip`는 원본 대조 5문항 호환성 표본입니다.',
        '- 실행 중단 시 GUI의 이어서 작업에서 project.json을 열고 전체 자동 변환을 누릅니다. 소스 해시와 캐시 키·프로파일 버전을 확인합니다.',
        '- 코드 변경 후 `python -m v2.calibrate`, `python -m v2.run_registered`, `python -m v2.evaluate`, `python -m v2.verify`, `python -m v2.reports` 순으로 재실행합니다. CLI는 프로젝트 .venv Python을 사용합니다.',
        '- 정확도 평가용 새 필기/실기 기준 데이터를 충분히 구축하고 학습 표본과 분리하는 작업이 최우선입니다. 사용자에게 전체 문항 수동 입력을 요구하는 방식은 도입하지 않았습니다.','',
        '## 보존 및 환경','',
        '- 개발 전 백업: `private/backups/pre-v2-20261124-233305/` 및 SHA-256 manifest.json.',
        '- 앱의 HTML/JS/CSS와 기존 JSON/ZIP 및 원본 PDF는 비교 검사합니다. 실제 사용자 브라우저 IndexedDB는 열거나 초기화하지 않았습니다. 따라서 해당 브라우저 기록의 독립 백업을 생성했다는 주장은 하지 않습니다.',
        '- 기본 환경에서 패키지 다운로드·Ollama 접속·Chrome 시작이 제한됐습니다. 승인된 환경에서 라이브러리 설치, 로컬 모델 확인, 실제 Chrome 회귀 검사를 수행했습니다. 교재 데이터 외부 전송은 하지 않았습니다.',
        '- 동시 체크포인트의 Windows 파일 교체 충돌을 실제 실행에서 발견해 고유 임시 파일·동기화·제한된 재시도로 수정했습니다. 이 수정 전 실행은 중단됐고 캐시로 재개했습니다.']
    write('DEVELOPMENT-STATUS.md',status)
    verification=['# V2 검증 기록','','정확도 목표 미달이며 제품 완성 판정은 보류합니다.','',
        '## 실행한 자동 검사','',
        '- Python 신규 21개 테스트: 오류 승인 차단, 정답 불일치, 해설 겹침, 워터마크 오인 방지, 회차별 동일 문제 보존, 중복 보류, 프로파일 회귀 복구, 표본 분리, 캐시 복구, 부모/소문항, 과목 전환과 메타데이터 표기, AI 근거·원격 모델 차단, 동시 JSON 저장, 대표 페이지 보조 분석 실패 후 실제 파이프라인 계속 실행, Tesseract TSV 인용 부호 파싱, 원본 PDF 출력 경로 차단.',
        '- 기존 Node 앱 컨트롤러 테스트: ZIP/해시·가져오기·풀이·서술형·오답·북마크·시험 중 해설 숨김·복원·기한·백업·충돌·저장 실패·과거 정답 스냅샷.',
        '- 설치된 실제 Chrome의 별도 컨텍스트: 기존 DOM/IndexedDB 회귀 18항목 통과. 345/520/800/1024/1366/1440px 모의 화면 포함.',
        '- 새로운 원본 대조 ZIP 2개를 실제 기존 앱에 가져오기: 객관식 정답 표시, 실기 자기 채점, 원본 확대, 메모·북마크, 전체 백업 후 빈 컨텍스트 복원 통과.',
        '- Tkinter 실제 위젯 초기화, 기존 작업 사본 로드, 원본 렌더링·좌표 표시, 프로파일 편집 창 확인.',
        '- gemma4:e2b 실제 로컬 CPU 요청: 시험 문장과 필기 328쪽 OCR 표본의 JSON·원문 인용 검사 통과. 구조 판정의 실제 정확도는 미측정이며 정답 확정에 사용하지 않았습니다.',
        '- 원본 PDF 백업 해시 비교, 기존 앱 파일 및 기존 작업 JSON/ZIP 해시 비교, 생성 PNG 디코딩·ZIP SHA-256 검증.',
        '- 테스트별 종료 코드는 private/v2/test-results.json, 로그는 test-logs/, 브라우저 결과는 browser-result.json.','',
        '## 미검증','',
        '- 필기/실기 각 100~200문항 신규 독립 대조, 전권 정답 정확도, 전권 정답 노출 0건, 완전한 기대 문항 수.',
        '- 실물 갤럭시 폴드7·iPad Pro, Safari, 화면 회전/접힘, HTTPS Service Worker 오프라인 재실행.',
        '- 사용자 실제 IndexedDB 기록 백업·복원. 별도 테스트 저장소만 사용했습니다.',
        '- GPU OOM 주입 및 GPU OCR 속도 비교, 독립 OCR의 대규모 한국어 정확도, Paddle/PP-Structure 비교. Tesseract는 별도 6페이지에서만 비교했습니다.',
        '- 전권에서 별도 정답표와 페이지 연결을 자동 확정하는 기능, 소문항·배점 완전성.',
        '- Chrome headless dump-dom만으로는 비동기 IndexedDB 완료를 기다리지 못해 검사를 대체하지 않았습니다. Playwright의 실제 설치 Chrome에서 완료 조건을 기다려 통과했습니다.']
    write('V2-VERIFICATION.md',verification)

if __name__=='__main__':main()
