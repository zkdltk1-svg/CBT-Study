'use strict';

// Parse only calculator notation. Values stay complex and unrounded until display.
function calculate(text,degrees=true,ans=Complex.ZERO,variable=null,memory=Complex.ZERO){
 const unit=degrees?Math.PI/180:1;
 const tokens=text.replaceAll('×','*').replaceAll('÷','/').replaceAll('−','-')
  .match(/(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?|[a-z]+|[^\s]/gi)||[];
 if(!tokens.length||tokens.length>256)throw Error('계산식을 확인하세요.');
 let pos=0;
 const constants=new Map([['m',memory],['π',Complex.PI],['pi',Complex.PI],['e',Complex.E],['i',Complex.I],['j',Complex.I],['ans',ans]]);
 if(variable!==null)constants.set('x',new Complex(variable));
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
  if(["sinh","cosh","tanh"].includes(key))return x[key]();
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
  if(Math.abs(c/d-Math.abs(n))<=Math.abs(n)*1e-13)return d===1?null:(n<0?'-':'')+c+'/'+d;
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

// MathLive supplies structured input; the numeric evaluator accepts only our grammar.
function naturalValue(raw,deg,ans,memory){
 let src=raw.replace(/\s/g,'').replaceAll('-:','/').replace(/(sin|cos|tan)\^\(-1\)/g,'a$1');
 if(src.length>600||src.includes('⬚'))throw Error('빈칸을 채워 주세요.');
 const run=(s,x)=>calculate(s,deg,ans,x,memory);
 if(!src.startsWith('int_'))return run(src);
 // Read one scalar or balanced group for each bound.
 let at=4;
 function bound(){
  const start=at;
  if(src[at]==='('){
   let depth=0;
   do{
    if(src[at]==='(')depth++;
    if(src[at]===')')depth--;
    at++;
   }while(depth&&at<src.length);
  }else{
   const token=src.slice(at).match(/^(?:pi|[\d.]+|e)/);
   if(!token)throw Error('적분 범위를 확인하세요.');
   at+=token[0].length;
  }
  const n=run(src.slice(start,at));
  if(n.im)throw Error('실수 범위를 입력하세요.');
  return n.re;
 }
 const a=bound();
 if(src[at++]!=='^')throw Error('상한을 입력하세요.');
 const b=bound();
 if(!/dX$/i.test(src))throw Error('적분식을 확인하세요.');
 const body=src.slice(at,-2);
 // Composite Simpson refinement for smooth real integrands.
 let prev;
 for(let n=16;n<=2048;n*=2){
  const step=(b-a)/n;
  let sum=0;
  for(let k=0;k<=n;k++){
   const z=run(body,a+step*k);
   if(z.im||!z.isFinite())throw Error('적분 범위를 확인하세요.');
   sum+=z.re*(k===0||k===n?1:k%2?4:2);
  }
  const result=sum*step/3;
  if(Math.abs(result-prev)<1e-12*Math.max(1,Math.abs(result)))return new Complex(result+(result-prev)/15);
  prev=result;
 }
 throw Error('수렴하지 않습니다.');
}

function mountCalculator(){
 if(typeof MathfieldElement==='undefined')return {toggle(on){if(on!==false)alert('계산기 파일을 불러오지 못했습니다. 연결 후 새로고침해 주세요.')}};
 MathfieldElement.fontsDirectory=new URL('vendor/fonts',document.baseURI).href;
 MathfieldElement.soundsDirectory=null;
 const box=document.createElement('section');
 box.id='calculator';
 box.hidden=true;
 box.setAttribute('aria-label','공학용 계산기');
 box.innerHTML='<div class="calc-head"><strong>CBT　<em>fx-570ES PLUS</em></strong><button aria-label="계산기 닫기">×</button></div>'+
 '<div class="calc-display"><div class="calc-mode"></div><math-field aria-label="계산식" math-virtual-keyboard-policy="manual"></math-field><output aria-live="polite"></output></div>'+
 '<div class="calc-pad"><div class="calc-top"></div><div class="calc-fns"></div><div class="calc-nums"></div></div>'+
 '<div class="calc-log" hidden></div><div class="calc-foot"><button>계산 기록</button><span title="크기 조절">◢</span></div>';
 document.body.append(box);
 const find=s=>box.querySelector(s),field=find('math-field'),out=find('output'),panel=find('.calc-log');
 field.smartFence=false;
 field.smartMode=false;
 field.inlineShortcuts={};
 field.menuItems=[];
 let deg=true,polar=false,eng=false,fraction=true,ans=Complex.ZERO,memory=Complex.ZERO,finished=false,modifier='';
 let x,y,w=334,h=642;
 const history=[];
 function key(parent,label,act,note=''){
  const btn=document.createElement('button');
  btn.type='button';
  btn.textContent=label;
  btn.dataset.note=note;
  btn.setAttribute('aria-label',label);
  btn.onpointerdown=e=>e.preventDefault();
  btn.onclick=act;
  parent.append(btn);
  return btn;
 }
 function status(){
  find('.calc-mode').textContent=[modifier,memory.abs()?'M':'',deg?'DEG':'RAD',polar?'r∠θ':'',eng?'ENG':'','Math'].filter(Boolean).join('　');
 }
 function render(){
  status();
  const text=calcText(ans,deg,polar,eng,fraction);
  out.setAttribute('aria-label',text);
  out.replaceChildren();
  for(const part of text.split(/(\d+\/\d+)/)){
   if(!part.includes('/')){out.append(part);continue}
   const stack=document.createElement('span');
   stack.className='calc-ratio';
   for(const item of part.split('/')){
    const row=document.createElement('span');
    row.textContent=item;
    stack.append(row);
   }
   stack.setAttribute('aria-label',part);
   out.append(stack);
  }
 }
 function closePanel(){panel.hidden=true}
 function menu(items){
  if(!panel.hidden){closePanel();return}
  panel.replaceChildren();
  panel.hidden=false;
  if(!items.length)panel.textContent='계산 기록이 없습니다.';
  for(const [name,fn] of items)key(panel,name,()=>{closePanel();fn()});
 }
 function solve(){
  try{
   const src=field.getValue('ascii-math');
   if(field.value.includes('\\placeholder'))throw Error('빈칸을 채워 주세요.');
   const result=naturalValue(src,deg,ans,memory);
   ans=result;
   finished=true;
   render();
   const saved={value:field.value,deg,result};
   history.unshift([src+' = '+calcText(result,deg,polar,eng,fraction)+' · '+(deg?'DEG':'RAD'),()=>{
    field.value=saved.value;deg=saved.deg;ans=saved.result;finished=true;render();
   }]);
   if(history.length>30)history.pop();
  }catch(error){out.removeAttribute('aria-label');out.textContent=error.message;finished=false}
 }
 function insert(s){
  if(finished){
   field.value=/^(\+|-|\\times|\\div|\^|\\angle)/.test(s)?'\\mathrm{Ans}':'';
   field.position=field.lastOffset;
  }
  finished=false;
  field.focus({preventScroll:true});
  field.insert(s,{format:'latex',selectionMode:'placeholder'});
 }
 function move(cmd){
  finished=false;
  field.focus({preventScroll:true});
  field.executeCommand(cmd);
 }
 const modes=[
  ['DEG · 도',()=>{deg=true;render()}],['RAD · 라디안',()=>{deg=false;render()}],
  ['a+bi · 직교형',()=>{polar=false;render()}],['r∠θ · 극좌표',()=>{polar=true;render()}],
  ['∠ · 각도 입력',()=>insert('\\angle')],['i · 허수 단위',()=>insert('i')],
  ['X · 적분 변수',()=>insert('X')],['M 지우기',()=>{memory=Complex.ZERO;status()}]
 ];
 const top=find('.calc-top');
 for(const label of ['SHIFT','ALPHA'])key(top,label,()=>{modifier=modifier===label?'':label;status()});
 const arrows=document.createElement('div');
 arrows.className='calc-arrows';
 top.append(arrows);
 for(const [label,cmd] of [['▲','moveUp'],['◀','moveToPreviousChar'],['▶','moveToNextChar'],['▼','moveDown']])
  key(arrows,label,()=>move(cmd));
 key(top,'MODE',()=>menu(modes),'SETUP');
 key(top,'ON',()=>{field.value='';ans=Complex.ZERO;finished=false;modifier='';closePanel();render()});
 const simple={
  '□/□':'\\frac{#@}{#?}','√':'\\sqrt{#?}','x²':'^{2}','x⁻¹':'^{-1}','xʸ':'^{#?}',
  'logₐ':'\\frac{\\ln(#?)}{\\ln(#?)}','×':'\\times','÷':'\\div','−':'-','(−)':'-',
  '×10ˣ':'\\times10^{#?}','Ans':'\\mathrm{Ans}','∫':'\\int_{#?}^{#?}#?\\,\\mathrm{d}X',
  'log':'\\log(','ln':'\\ln(','sin':'\\sin(','cos':'\\cos(','tan':'\\tan('
 };
 const alt={'sin':['sin⁻¹','\\sin^{-1}('],'cos':['cos⁻¹','\\cos^{-1}('],'tan':['tan⁻¹','\\tan^{-1}('],
  'log':['10ˣ','10^{#?}'],'ln':['eˣ','e^{#?}'],'×10ˣ':['π','\\pi'],'(−)':['∠','\\angle'],
  'x²':['x³','^{3}'],'xʸ':['ⁿ√','^{\\frac{1}{#?}}'],'x⁻¹':['x!','!'],'√':['³√','^{\\frac{1}{3}}'],
  'hyp':['Abs','\\operatorname{abs}('],'ENG':['i','i'],')':['X','X'],'M+':['M−',''],'AC':['OFF','']};
 const alpha={')':'X','ENG':'i','×10ˣ':'e','M+':'M'};
 function press(label){
  const mod=modifier;
  modifier='';
  status();
  if(mod==='ALPHA'&&alpha[label])return insert(alpha[label]);
  if(mod==='SHIFT'&&alt[label]){
   if(label==='AC')return toggle(false);
   if(label==='M+'){memory=memory.sub(ans);status();return}
   return insert(alt[label][1]);
  }
  if(mod==='hyp'&&['sin','cos','tan'].includes(label))return insert('\\operatorname{'+label+'h}(');
  switch(label){
   case 'CALC':case '=':return solve();
   case 'AC':field.value='';finished=false;out.removeAttribute('aria-label');out.textContent='0';return;
   case 'DEL':return move('deleteBackward');
   case 'hyp':modifier='hyp';status();return;
   case 'M+':memory=memory.add(ans);status();return;
   case 'RCL':return insert('M');
   case 'S⇔D':fraction=!fraction;eng=false;render();return;
   case 'ENG':eng=!eng;fraction=false;render();return;
   case '°′″':{
    const n=Math.abs(ans.re),sec=Math.round(n*3600000)/1000;
    out.textContent=(ans.re<0?'-':'')+Math.floor(sec/3600)+'° '+Math.floor(sec%3600/60)+'′ '+ +(sec%60).toFixed(3)+'″';
    return;
   }
   default:insert(simple[label]||label);
  }
 }
 for(const [group,labels] of [['.calc-fns','CALC ∫ x⁻¹ logₐ □/□ √ x² xʸ log ln (−) °′″ hyp sin cos tan RCL ENG ( ) S⇔D M+'],['.calc-nums','7 8 9 DEL AC 4 5 6 × ÷ 1 2 3 + − 0 . ×10ˣ Ans =']]){
  for(const label of labels.split(' ')){
   const btn=key(find(group),label,()=>press(label),alt[label]?.[0]||'');
   if(label==='DEL'||label==='AC')btn.className='calc-orange';
  }
 }
 find('.calc-foot button').onclick=()=>menu(history);
 find('.calc-head button').onclick=()=>toggle(false);
 function toggle(force){
  box.hidden=force===undefined?!box.hidden:!force;
  if(!box.hidden){fit();field.focus({preventScroll:true})}
  else field.blur();
 }
 field.addEventListener('input',()=>{finished=false});
 field.addEventListener('pointerdown',()=>{finished=false});
 document.addEventListener('keydown',e=>{
  if(box.hidden)return;
  if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();toggle(false);return}
  if(e.target.closest('input,textarea,select'))return;
  if(e.key==='Enter'||e.key==='='){e.preventDefault();e.stopImmediatePropagation();solve();return}
  if(e.target===field&&finished&&e.key.length===1&&!e.ctrlKey&&!e.metaKey){
   field.value=/^[+*/^-]$/.test(e.key)?'\\mathrm{Ans}':'';
   field.position=field.lastOffset;
   finished=false;
  }
  if(e.target!==field&&/^[0-9.+*/^()iX-]$/.test(e.key)){
   e.preventDefault();e.stopImmediatePropagation();insert(e.key);
  }
 },true);
 box.addEventListener('keydown',e=>e.stopPropagation());
 render();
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
