"""배포용 예제는 직접 작성한 문항으로만 생성한다."""
import io,json,sys,zipfile
from pathlib import Path
import os
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bank import ROOT,sha
font=ImageFont.truetype(str(Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'/'malgun.ttf'),30)
def image(lines):
    im=Image.new('RGB',(820,len(lines)*56+40),'white');d=ImageDraw.Draw(im)
    for i,t in enumerate(lines):d.text((22,i*56+13),t,font=font,fill='#263a32')
    buf=io.BytesIO();im.save(buf,format='PNG');return buf.getvalue()
sets=[(['6 Ω 저항에 12 V를 인가했다. 전류는?','① 0.5 A    ② 2 A    ③ 6 A    ④ 72 A'],['I = V / R = 12 / 6 = 2 A'],2),
      (['3 Ω과 7 Ω을 직렬로 연결했다. 합성 저항은?','① 2.1 Ω    ② 4 Ω    ③ 10 Ω    ④ 21 Ω'],['직렬 합성 저항은 3 + 7 = 10 Ω이다.'],3),
      (['2 kW 기기를 3시간 사용했다. 전력량을 구하시오.'],['전력량 = 전력 × 시간 = 2 × 3 = 6 kWh'],0)]
b=dict(format=1,id='original-demo',version=1,title='전기 기초 · 직접 만든 예제',pdfId='author-created',questions=[],hashes={})
with zipfile.ZipFile(ROOT/'app/sample.zip','w') as z:
    for i,(lines,exp,answer) in enumerate(sets,1):
        imgs=[]
        for k,ls in enumerate([lines,exp]):
            name=f'images/demo-{i}-{k}.png';data=image(ls);z.writestr(name,data);b['hashes'][name]=sha(data);imgs.append(name)
        b['questions'].append(dict(id=f'demo-{i}',rev=1,number=i,year='예제',round='연습',certificate='전기 기초',subject='회로 기초',page=i,bookPage=str(i),sourcePages=[i],explanationPages=[i],text=lines[0],images=imgs[:1],explanations=imgs[1:],options=[1,2,3,4] if answer else [],answer=dict(kind='single' if answer else 'self',ids=[answer] if answer else [],page=i),type='choice' if answer else 'calculation',status='ready',reasons=[],tags=['직접 제작']))
    data=json.dumps(b,ensure_ascii=False).encode();z.writestr('bank.json',data);z.writestr('bank.sha256',sha(data))
for size in [192,512]:
    im=Image.new('RGB',(size,size),'#184e44');d=ImageDraw.Draw(im);d.rounded_rectangle((size*.19,size*.15,size*.81,size*.85),radius=size*.06,fill='#f2efdc')
    for y in [.36,.5,.64]:d.line((size*.34,size*y,size*.67,size*y),fill='#184e44',width=size//25)
    im.save(ROOT/f'app/icon{size}.png')
