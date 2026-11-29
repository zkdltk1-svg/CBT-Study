"""Produce original-only page strips for efficient source number review."""
import argparse
from pathlib import Path
from PIL import Image,ImageDraw
from v3.survey import natural
from v3.visual import read_image
from v3.source_files import image_files, refresh_sources
import cv2


def build(source,out,start,count,group=4):
    if out.exists(): raise ValueError('output already exists')
    source=source.resolve();refresh_sources()
    out.mkdir(parents=True);files=image_files(source)
    for offset in range(0,count,group):
        subset=files[start-1+offset:min(start-1+offset+group,start-1+count)]
        if not subset: break
        canvas=Image.new('RGB',(len(subset)*400,1640),'white');draw=ImageDraw.Draw(canvas)
        for i,path in enumerate(subset):
            pic=Image.fromarray(cv2.cvtColor(read_image(path),cv2.COLOR_BGR2RGB));w=pic.width
            # Both strips are intentionally generous to include column margins.
            canvas.paste(pic.crop((0,0,200,1600)),(i*400,40))
            x=round(w*.44);canvas.paste(pic.crop((x,0,x+200,1600)),(i*400+200,40))
            draw.text((i*400,10),f'{start+offset+i} {path.name}',fill='black');pic.close()
        canvas.save(out/f'{start+offset:05}-{start+offset+len(subset)-1:05}.png');canvas.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--start',type=int,required=True);p.add_argument('--count',type=int,required=True)
    a=p.parse_args();build(a.source,a.output,a.start,a.count)


if __name__=='__main__':main()
