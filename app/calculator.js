'use strict';

// Parse only calculator notation. Values stay complex and unrounded until display.
function calculate(text,degrees=true,ans=Complex.ZERO){
 const unit=degrees?Math.PI/180:1;
 const tokens=text.replaceAll('×','*').replaceAll('÷','/').replaceAll('−','-')
  .match(/(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?|[a-z]+|[^\s]/gi)||[];
 if(!tokens.length||tokens.length>256)throw Error('계산식을 확인하세요.');
 let pos=0;
 const constants=new Map([['π',Complex.PI],['pi',Complex.PI],['e',Complex.E],['i',Complex.I],['j',Complex.I],['ans',ans]]);
 const priority=new Map([['+',1],['-',1],['*',2],['/',2],['∠',3],['^',4]]);
 function close(){
  if(tokens[pos++]!==')')throw Error('닫는 괄호가 필요합니다.');
 }
 function atom(){
  const key=tokens[pos++]?.toLowerCase();
  if(!key)throw Error('수식을 완성하세요.');
  if(key==='-'||key==='+')return expression(4).mul(key==='-'?-1:1);
  if(key==='('){const value=expression(1);close();return value}
  if(constants.has(key))return constants.get(key);
  if(/^[\d.]/.test(key)&&Number.isFinite(Number(key)))return new Complex(Number(key));
  if(tokens[pos++]!=='(')throw Error('수식을 확인하세요.');
  const x=expression(1);
  close();
  if(['sin','cos','tan'].includes(key)){
   const r=x.mul(unit);
   if(key==='tan'&&!r.im&&Math.abs(Math.cos(r.re))<1e-15)throw Error('정의되지 않은 각도입니다.');
   if(!r.im&&Number.isInteger(r.re/(Math.PI/2))){
    if(key==='cos'&&Math.abs(Math.sin(r.re))>0.5)return Complex.ZERO;
    if(key!=='cos'&&Math.abs(Math.cos(r.re))>0.5)return Complex.ZERO;
   }
   return r[key]();
  }
  if(['asin','acos','atan'].includes(key))return x[key]().div(unit);
  if(key==='sqrt'||key==='√')return x.sqrt();
  if(key==='ln')return x.log();
  if(key==='log')return x.log().div(Math.LN10);
  if(key==='abs')return new Complex(x.abs());
  if(key==='arg')return new Complex(x.arg()/unit);
  throw Error('지원하지 않는 함수입니다.');
 }
 function expression(min){
  let left=atom();
  while(pos<tokens.length){
   const token=tokens[pos];
   const implicit=/^[a-zπ(√]/i.test(token);
   const op=implicit?'*':token;
   const level=priority.get(op);
   if(!level||level<min)break;
   if(!implicit)pos++;
   const right=expression(op==='^'?level:level+1);
   if(op==='∠'){
    if(left.im||right.im)throw Error('크기와 각도는 실수로 입력하세요.');
    left=new Complex({abs:left.re,arg:right.re*unit});
   }else{
    if(op==='/'&&!right.abs())throw Error('0으로 나눌 수 없습니다.');
    left=left[{'+':'add','-':'sub','*':'mul','/':'div','^':'pow'}[op]](right);
   }
   if(!left.isFinite())throw Error('계산 범위를 벗어났습니다.');
  }
  return left;
 }
 const result=expression(1);
 if(pos!==tokens.length||!result.isFinite())throw Error('수식 또는 계산 범위를 확인하세요.');
 return result;
}

// Stop if the fraction would need a large denominator or lose display precision.
function asFraction(n){
 if(!n||Number.isInteger(n))return null;
 let a=0,b=1,c=1,d=0,x=Math.abs(n);
 for(let i=0;i<32;i++){
  const k=Math.floor(x);
  [a,c]=[c,a+k*c];
  [b,d]=[d,b+k*d];
  if(d>100000||!Number.isSafeInteger(c))break;
  if(Math.abs(c/d-Math.abs(n))<=Math.abs(n)*1e-13)return (n<0?'-':'')+c+'/'+d;
  x=1/(x-k);
 }
 return null;
}

function calcText(z,degrees,polar,eng,fraction=false){
 function num(n){
  if(!n)return '0';
  if(fraction&&!polar){
   const ratio=asFraction(n);
   if(ratio)return ratio;
  }
  const exponent=eng?Math.floor(Math.log10(Math.abs(n))/3)*3:0;
  const scale=10**exponent;
  if(!scale)return n.toExponential(10);
  return String(+((n/scale).toPrecision(12)))+(exponent?'×10^'+exponent:'');
 }
 if(polar&&z.abs())return num(z.abs())+' ∠ '+num(z.arg()*(degrees?180/Math.PI:1))+(degrees?'°':' rad');
 const tiny=z.abs()*1e-15;
 const real=Math.abs(z.re)<=tiny?0:z.re,imag=Math.abs(z.im)<=tiny?0:z.im;
 if(!imag)return num(real);
 return (real?num(real)+(imag<0?' − ':' + '):imag<0?'−':'')+num(Math.abs(imag))+'i';
}

function mountCalculator(){
 const box=document.createElement('section');
 box.id='calculator';
 box.hidden=true;
 box.setAttribute('aria-label','공학용 계산기');
 box.innerHTML=`
  <div class="calc-head"><strong>⠿　공학용 계산기</strong><button type="button" aria-label="계산기 닫기">✕</button></div>
  <div class="calc-screen"><input aria-label="계산식" placeholder="계산식 입력" inputmode="none" autocomplete="off" maxlength="512" spellcheck="false"><output aria-live="polite">0</output></div>
  <div class="calc-options"></div>
  <div class="calc-keys"></div>
  <div class="calc-log" hidden></div>
  <div class="calc-foot">복소수 3+4i　·　극좌표 5∠30<span title="크기 조절">◢</span></div>`;
 document.body.append(box);
 const find=selector=>box.querySelector(selector);
 const input=find('input'),output=find('output'),keys=find('.calc-keys'),log=find('.calc-log');
 let degrees=true,polar=false,eng=false,fraction=false,ans=Complex.ZERO,finished=false;
 function render(){output.textContent=calcText(ans,degrees,polar,eng,fraction)}
 function key(parent,label,fn,kind=''){
  const b=document.createElement('button');
  b.type='button';
  b.className=kind;
  b.textContent=label;
  b.onclick=fn;
  parent.append(b);
  return b;
 }
 function history(on){
  log.hidden=!on;
  keys.hidden=on;
  historyKey.textContent=on?'키패드':'기록';
 }
 const options=find('.calc-options');
 const angle=key(options,'DEG',()=>{degrees=!degrees; angle.textContent=degrees?'DEG':'RAD';render()});
 const form=key(options,'a+bi',()=>{polar=!polar;fraction=false;form.textContent=polar?'r∠θ':'a+bi';format()});
 function format(){
  notation.setAttribute('aria-pressed',String(eng));
  ratio.setAttribute('aria-pressed',String(fraction));
  render();
 }
 const notation=key(options,'ENG',()=>{eng=!eng;fraction=false;format()});
 const ratio=key(options,'분수',()=>{fraction=!fraction;eng=false;polar=false;form.textContent='a+bi';format()});
 const historyKey=key(options,'기록',()=>history(log.hidden));
 log.textContent='계산 결과를 누르면 다시 사용할 수 있습니다.';
 function solve(){
  try{
   const source=input.value.trim();
   ans=calculate(source,degrees,ans);
   render();
   finished=true;
   const value=ans;
   if(!log.children.length)log.textContent='';
   const row=key(log,source+' = '+output.textContent+' · '+angle.textContent,()=>{
    ans=value;
    input.value='Ans';
    finished=true;
    render();
    history(false);
   });
   log.prepend(row);
   if(log.children.length>30)log.lastElementChild.remove();
  }catch(err){output.textContent=err.message;finished=false}
 }
 function insert(text){
  if(finished&&text!=='⌫'){
   input.value=/^[+−×÷^∠*/-]/.test(text)?'Ans':'';
   finished=false;
  }
  finished=false;
  const a=input.selectionStart,b=input.selectionEnd;
  if(text==='⌫')input.setRangeText('',a===b?Math.max(0,a-1):a,b,'end');
  else if(input.value.length<500)input.setRangeText(text,a,b,'end');
  input.scrollLeft=input.scrollWidth;
 }
 const commands={'AC':()=>{input.value='';output.textContent='0';finished=false},'=':solve};
 const symbols={'x²':'^2','xʸ':'^','1/x':'1÷(','√':'√(','×10ⁿ':'×10^','a/b':'÷'};
 const layout=[
  'sin cos tan log ln','asin acos atan √ x²','π e i ∠ xʸ',
  '( ) 1/x a/b ×10ⁿ','7 8 9 ⌫ AC','4 5 6 × ÷','1 2 3 + −','0 . Ans ='
 ];
 for(const label of layout.join(' ').split(' ')){
  const text=symbols[label]||(/^[a-z]+$/.test(label)&&label.length>1?label+'(':label);
  key(keys,label,commands[label]||(()=>insert(text)),label==='='?'primary':/^[0-9.]$/.test(label)?'digit':'');
 }
 input.oninput=()=>{finished=false};
 input.onclick=()=>{finished=false};
 function toggle(force){
  box.hidden=force===undefined?!box.hidden:!force;
  if(!box.hidden){fit();input.focus({preventScroll:true})}
 }
 find('.calc-head button').onclick=()=>toggle(false);
 document.addEventListener('keydown',e=>{
  if(box.hidden)return;
  if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();toggle(false);return}
  if(e.target.closest('textarea,input,select')&&e.target!==input)return;
  e.stopImmediatePropagation();
  if(e.ctrlKey||e.altKey||e.metaKey)return;
  if(e.key==='Enter'&&e.target.tagName==='BUTTON')return;
  if(e.key==='Enter'||e.key==='='){e.preventDefault();solve()}
  else if(e.target!==input&&(/^[0-9.+*/^()iπ-]$/i.test(e.key)||e.key==='Backspace')){
   e.preventDefault();insert(e.key==='Backspace'?'⌫':e.key);
  }else if(e.target===input&&finished&&e.key.length===1){
   input.value=/^[+*/^-]$/.test(e.key)?'Ans':'';
   finished=false;
  }
 },true);
 let x,y,w=344,h=554;
 function fit(){
  const width=Math.min(w,innerWidth-12),height=Math.min(h,innerHeight-12);
  x=Math.max(6,Math.min(x??innerWidth-width-16,innerWidth-width-6));
  y=Math.max(6,Math.min(y??68,innerHeight-height-6));
  Object.assign(box.style,{left:x+'px',top:y+'px',width:width+'px',height:height+'px'});
 }
 function drag(handle,resize){
  handle.onpointerdown=e=>{
   if(e.button!==0)return;
   e.preventDefault();
   handle.setPointerCapture(e.pointerId);
   const ox=x,oy=y,ow=box.offsetWidth,oh=box.offsetHeight;
   handle.onpointermove=m=>{
    if(m.pointerId!==e.pointerId)return;
    const dx=m.clientX-e.clientX,dy=m.clientY-e.clientY;
    if(resize){
     w=Math.max(280,Math.min(innerWidth-ox-6,ow+dx));
     h=Math.max(390,Math.min(innerHeight-oy-6,oh+dy));
    }else{x=ox+dx;y=oy+dy}
    fit();
   };
   handle.onlostpointercapture=()=>{handle.onpointermove=null};
  };
 }
 drag(find('.calc-head strong'),false);
 drag(find('.calc-foot span'),true);
 window.addEventListener('resize',()=>{if(!box.hidden)fit()});
 return {toggle};
}
const studyCalculator=mountCalculator();
