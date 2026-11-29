"""Offline release rehearsal. This module is never called by ZIP export."""
import argparse
from pathlib import Path
import json
import zipfile

from v3.check_quality_regression import compare_regions
from v3.reviewed_release import REGISTRY, read
from v3.source_files import resolve_source
from PIL import Image


def contained(box, area):
    return all(area[i] <= box[i] for i in (0, 1)) and all(box[i] <= area[i] for i in (2, 3))


def eligible(q, exported):
    """Restrict the trial to simple, positively anchored, same-column questions."""
    if any(exported.get(k) for k in ('qualityWarnings', 'artifactWarnings', 'continuationWarnings')):
        return False
    if any(len(q[k]) != 1 for k in ('question_regions', 'solution_regions', 'answer_region')):
        return False
    question, solution, answer = (q[k][0] for k in ('question_regions', 'solution_regions', 'answer_region'))
    if any((r['page'], r['source']) != (q['page'], q['source']) for r in (question, solution, answer)):
        return False
    qb, sb = question['box'], solution['box']
    if qb[0::2] != sb[0::2] or abs(qb[3]-sb[1]) > .001 or not contained(answer['box'], sb):
        return False
    v = q['validation_evidence']
    if v.get('explanationMarkerScore', 0) < .90 or not contained(v['numberBox'], qb):
        return False
    choices = sorted(q['choice_regions'], key=lambda x: x['box'][1])
    if ([c['value'] for c in choices] != [1,2,3,4]
            or any(not contained(c['box'], qb) or c['score'] < .78 for c in choices)
            or any(a['box'][3] > b['box'][1] for a,b in zip(choices, choices[1:]))):
        return False
    audit = q['answerAudit']
    value = q['answer']
    if value not in (1,2,3,4) or audit['acceptedValue'] != value or len(audit['candidates']) != 1:
        return False
    e = audit['candidates'][0]
    return (e['insideSolution'] and e['trailingPosition'] and e['ownerPathValid']
            and e['labelScore'] >= .90 and all(item and item['value'] == value
                and (item.get('score') or 0) >= .80 and (item.get('margin') or 0) >= .12
                for item in (e['candidate'], e.get('interior'), e.get('strokes'))))


def evaluate(source, batch):
    results = []
    sizes = {}
    for entry in read(REGISTRY)['banks']:
        # The direct-build reference uses a different coordinate format.
        if 'coordinates' in entry:
            continue
        folder, = batch.glob(f"*-{entry['year']}-round-{entry['round']}")
        raw = {q['number']: q for q in read(folder/'quality/ownership.json')['questions']}
        exported = {q['number']: q for q in read(folder/'candidate-bank/manifest.json')['questions']}
        with zipfile.ZipFile(entry['file']) as archive:
            review = json.loads(archive.read('bank.json'))['questions']
        for known in review:
            number = known['number']
            q = raw[number]
            row = dict(sitting=folder.name, number=number, eligible=bool(eligible(q, exported[number])), differences=[])
            if row['eligible']:
                if q['answer'] not in known['answer']['ids']:
                    row['differences'].append('printed-answer')
                for kind, field in (('images','question_regions'), ('explanations','solution_regions')):
                    reference = []
                    for a in known['provenance']['areas']:
                        if a['kind'] != kind:
                            continue
                        name = a['sourceFile']
                        if name not in sizes:
                            with Image.open(resolve_source(source,name)) as im:
                                sizes[name] = im.size
                        reference.append(dict(source=name, page=a['page'],
                            box=[v/sizes[name][i%2] for i,v in enumerate(a['pixelBox'])]))
                    actual = q[field]
                    missing = compare_regions(dict(expectedRegions=reference), actual, source)
                    extra = compare_regions(dict(expectedRegions=actual), reference, source)
                    row['differences'] += [f'{kind}:reference-content:{e}' for e in missing]
                    row['differences'] += [f'{kind}:additional-content:{e}' for e in extra]
            results.append(row)
    return dict(scope='historical reviewed comparison; these cases also informed prior extraction development',
                tested=len(results), eligible=sum(r['eligible'] for r in results),
                differing=sum(bool(r['differences']) for r in results), results=results)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('source','batch','output'):
        cli.add_argument(name,type=Path)
    args = cli.parse_args()
    result = evaluate(args.source,args.batch)
    with args.output.open('x',encoding='utf8') as stream:
        json.dump(result,stream,indent=2,ensure_ascii=False)
    print({k:result[k] for k in ('tested','eligible','differing')})
