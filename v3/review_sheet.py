"""Create local contact sheets of review crops; not a verification step."""
import json
import argparse
from pathlib import Path
from PIL import Image,ImageDraw


def main(kind='question_regions',root=Path('private/v3/v35-padding12-352-366'),out=None):
    result=json.loads((root/'ownership.json').read_text(encoding='utf8'))
    screen=json.loads(Path('private/v3/v34-screen-352-366.json').read_text(encoding='utf8'))
    keys={(x['page'],x['number']) for x in screen['items'] if x['category']=='A-candidate'}
    records=[q for q in result['questions'] if (q['page'],q['number']) in keys]
    out=out or Path('private/v3/v35-question-contact' if kind=='question_regions' else 'private/v3/v35-solution-contact');out.mkdir(exist_ok=False)
    for start in range(0,len(records),4):
        pics=[]
        for q in records[start:start+4]:
            path=root/q[kind][0]['reviewCrop']
            with Image.open(path) as im:
                im.thumbnail((1000,700));pics.append((q,im.copy()))
        canvas=Image.new('RGB',(1000,sum(p.height+45 for _,p in pics)),'white');d=ImageDraw.Draw(canvas);y=0
        for q,im in pics:
            d.text((10,y+5),f"{q['page']} Q{q['number']}",fill='black');y+=35
            canvas.paste(im,(0,y));y+=im.height+10;im.close()
        canvas.save(out/f'{start+1:02}-{start+len(pics):02}.png');canvas.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--kind',choices=['question_regions','solution_regions'],default='question_regions');parser.add_argument('--root',type=Path,default=Path('private/v3/v35-padding12-352-366'));parser.add_argument('--output',type=Path)
    args=parser.parse_args();main(args.kind,args.root,args.output)
