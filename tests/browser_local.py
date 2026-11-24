"""브라우저 파일 모드에서 DOM/IndexedDB를 검증. 서비스 워커 검사는 browser_test.py 사용."""
from base64 import b64encode
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]
app=ROOT/'app'
html=(app/'index.html').read_text(encoding='utf8')
html=re.sub(r'<link[^>]*>', '', html)
html=html.replace('</title>','</title><style>'+(app/'style.css').read_text(encoding='utf8')+'</style>')
html=re.sub(r'<script src="([^"]+)"></script>',lambda m:'<script>'+ (app/m[1]).read_text(encoding='utf8').replace("'certificate-cbt'","'certificate-cbt-test-'+location.search")+'</script>',html)
data=b64encode((app/'sample.zip').read_bytes()).decode()
script=r"""
(async()=>{
 const results=[],note=t=>{results.push(t);out.innerText=results.join('\n')};
 const out=document.createElement('pre');document.body.prepend(out);
 const assert=(ok,t)=>{if(!ok)throw Error(t);note('통과 · '+t)};
 try{
  window.confirm=()=>true;
  await queue;
  if(!db)throw Error('IndexedDB 초기화 실패');
  const phase=sessionStorage.getItem('cbt-check-phase'+location.search);
  async function press(t){let el=[...view.querySelectorAll('button')].find(e=>e.textContent===t);if(!el)throw Error(t);el.click();await queue}
  if(phase){
   results.push(...JSON.parse(phase));
   assert(active()&&active().index===1&&active().answers['demo-1']===2,'브라우저 새로고침 후 시험 재개');
   for(const width of [345,520,800,1024,1366,1440]){
    let frame=document.createElement('iframe');frame.style.width=width+'px';frame.style.height='800px';frame.style.border='0';document.body.append(frame);
    let doc=frame.contentDocument;doc.open();doc.write('<!doctype html><meta charset=utf-8><style>'+document.querySelector('style').textContent+'</style>'+document.querySelector('header').outerHTML+view.outerHTML);doc.close();
    await Promise.all([...doc.images].map(img=>img.decode()));
    assert(doc.documentElement.scrollWidth<=frame.contentWindow.innerWidth,'화면 폭 '+width+'px 가로 넘침 검사');
    frame.remove()
   }
   await change(s=>s.deadline=Date.now()-1);await clock();assert(active().done,'복원 시험 자동 제출');
   sessionStorage.removeItem('cbt-check-phase'+location.search);
   note('브라우저 로컬 검사 완료');document.title='CBT 검증 통과 '+(results.length-1)+'항목';return
  }
  const file=await(await fetch('data:application/zip;base64,DATA')).blob();
  await loadZip(file);await loadZip(file);assert(all('b:').length===1,'문제은행 가져오기와 중복 제거');

  await press('학습 시작');await press('1번');await press('정답 확인');assert(active().results['demo-1']==='오답','문제 풀이와 오답 채점');
  let pic=view.querySelector('img.question');await pic.decode();assert(pic.naturalWidth>0,'저장 이미지 디코딩');
  await press('북마크');assert(records.get(noteKey(active().bankId,'demo-1')).mark,'북마크 저장');
  home();let subset=[...view.querySelectorAll('select')].find(s=>[...s.options].some(o=>o.value==='wrong'));subset.value='wrong';await press('학습 시작');assert(active().ids.join(',')==='demo-1','오답 재출제');
  home();await press('모의시험 시작');await press('2번');await press('다음 →');assert(!view.innerText.includes('정답 및 해설'),'시험 중 해설 숨김');
  db.close();records.clear();await openDB();current=records.get('active');show();assert(active().index===1&&active().answers['demo-1']===2,'IndexedDB 재연결 후 문항·답안 복원');
  await change(s=>s.deadline=Date.now()-1);await clock();assert(active().done&&active().results['demo-2']==='미응답','마감 시각 경과 후 자동 제출');
  let blob;download=(name,b)=>blob=b;await backup(true);let id=db.name;db.close();await new Promise((r,j)=>{let req=indexedDB.deleteDatabase(id);req.onsuccess=r;req.onerror=j});records.clear();await openDB();await restore(blob);await restore(blob);assert(all('s:').length===3&&all('b:').length===1,'전체 백업을 빈 저장소에 복원하고 중복 재검사');
  let refused=false;try{await readBank(file.slice(0,-10))}catch{refused=true}assert(refused,'손상 ZIP 차단');
  home();await press('모의시험 시작');await press('2번');await press('다음 →');sessionStorage.setItem('cbt-check-phase'+location.search,JSON.stringify(results));location.reload();
 }catch(err){note('실패 · '+err.message);document.title='CBT 검증 실패'}
})();
""".replace('DATA',data)
html=html.replace('</html>','<script>'+script+'</script></html>')
dest=ROOT/'private/work/browser-check.html';dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(html,encoding='utf8')

