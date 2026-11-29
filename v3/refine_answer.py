"""Remove weak answer-label false hits only when one strong hit remains."""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path

from PIL import Image


def refine(source, ownership, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or inside source')
    data = json.loads(ownership.read_text(encoding='utf8'))
    output.mkdir(parents=True)
    (output / 'review-crops').mkdir()
    changed = []
    for q in data['questions']:
        answers = q['answer_region']
        if len(answers) < 2:
            continue
        strong = [a for a in answers if a['score'] is not None and a['margin'] is not None
                  and a['score'] >= .80 and a['margin'] >= .10]
        if len(strong) != 1:
            continue
        winner = strong[0]
        matching = [r for r in q['solution_regions'] if r['page'] == winner['page']
                    and r['source'] == winner['source'] and r['box'][1] < winner['box'][1] < r['box'][3]]
        if len(matching) != 1:
            continue
        area = matching[0]
        new_bottom = min(area['box'][3], winner['box'][3] + .002)
        if new_bottom <= area['box'][1]:
            continue
        area['box'][3] = new_bottom
        area['evidence'] += '; trimmed-after-unique-strong-answer-label'
        src = (resolve_source(source, area['source'])).resolve()
        if source not in src.parents:
            raise ValueError('source path escapes input')
        with Image.open(src) as im:
            w, h = im.size
            pixels = [round(area['box'][i] * (w if i % 2 == 0 else h)) for i in range(4)]
            name = f"p{q['page']:05}-c{q['col']}-q{q['number']:02}-solution.png"
            im.crop(tuple(pixels)).save(output / 'review-crops' / name)
        area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
        q['answer_refinement'] = dict(accepted=winner, rejected=[a for a in answers if a is not winner],
                                      status='REVIEW', basis='unique-strong-candidate')
        q['answer_region'] = [winner]
        q['answer'] = winner['value']
        q['issues'].append('refined-answer-and-boundary-unverified')
        q['validation_status'] = 'REVIEW'
        changed.append((q['page'], q['number']))
    data['answerRefinement'] = {'changed': changed, 'status': 'REVIEW'}
    (output / 'ownership.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    return data['answerRefinement']


def main():
    p = argparse.ArgumentParser()
    for name in ('source', 'ownership', 'output'):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    print(json.dumps(refine(args.source, args.ownership, args.output)))


if __name__ == '__main__':
    main()
