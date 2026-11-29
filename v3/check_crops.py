"""Check review crops exactly reproduce pixels at the recorded source boxes."""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path
from PIL import Image,ImageChops


def check(source,folder):
    data=json.loads((folder/'ownership.json').read_text(encoding='utf8'))
    count=0;failures=[]
    for q in data['questions']:
        for kind in ('question_regions','solution_regions'):
            for area in q[kind]:
                if 'reviewCrop' not in area:continue
                count+=1
                with Image.open(resolve_source(source, area['source'])) as original, Image.open(folder/area['reviewCrop']) as actual:
                    expected=original.crop(tuple(area['originalPixelBox'])).convert('RGB')
                    if actual.size!=expected.size or ImageChops.difference(actual.convert('RGB'),expected).getbbox():
                        failures.append(area['reviewCrop'])
    return dict(crops=count,failures=failures,scope='pixel fidelity only; not content completeness or ownership')


def main():
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('folder',type=Path)
    a=p.parse_args();result=check(a.source,a.folder);print(json.dumps(result,ensure_ascii=False))
    if result['failures']:raise SystemExit(1)


if __name__=='__main__':main()
