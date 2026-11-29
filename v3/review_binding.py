"""Bind explicit source review to current extraction, without auto approval."""
from v3.source_files import resolve_source
import hashlib
import json
from PIL import Image
from v3.candidate_integrity import inspect_image, fragment_context


def binding(source, question):
    keys = ('page', 'number', 'col', 'question_regions', 'solution_regions',
            'answer_region', 'answer', 'answerAudit', 'qualityWarnings',
            'continuationWarnings', 'artifactWarnings', 'explanationRequirement',
            'validation_evidence', 'qualityNotes', 'recoveryHistory')
    record = {k: question[k] for k in keys if k in question}
    # A crop's temporary output name is not its identity; source geometry is.
    for key in ('question_regions', 'solution_regions'):
        record[key] = [{k:v for k,v in r.items() if k != 'reviewCrop'}
                       for r in question[key]]
    sources = {}
    for area in question['question_regions'] + question['solution_regions'] + question['answer_region']:
        path = (resolve_source(source, area['source'])).resolve()
        if source.resolve() not in path.parents:
            raise ValueError('source path outside input')
        sources[area['source']] = hashlib.sha256(path.read_bytes()).hexdigest()
    payload = dict(extraction=record, sourceHashes=sources)
    fingerprint = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode('utf8')).hexdigest()
    return dict(fingerprint=fingerprint, sourceHashes=sources)


def approve(source, question, decision):
    """Legacy banks stay compatible; audited extractions require bound review."""
    if not any(k in question for k in ('answerAudit','qualityWarnings','artifactWarnings')):
        return None
    current = binding(source, question)
    review = decision.get('extractionReview', {})
    if review.get('fingerprint') != current['fingerprint']:
        raise ValueError('source review is missing, stale, or for a different extraction')
    if not all(review.get(k) is True for k in ('sourceCompared','boundariesChecked','answerOwnershipChecked')):
        raise ValueError('explicit source, boundaries and ownership review required')
    if not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip():
        raise ValueError('reviewer required')
    if review.get('printedAnswer') != decision['printed_answer'] or review['printedAnswer'] not in (1,2,3,4):
        raise ValueError('bound review must record the printed answer')
    if question['answer'] != decision['printed_answer']:
        correction=review.get('answerCorrection',{})
        if (correction.get('from')!=question['answer'] or correction.get('to')!=decision['printed_answer']
                or not str(correction.get('reason','')).strip()):
            raise ValueError('explicit source-based answer correction required')
    warnings = sorted({w.get('code') or 'continuation:'+','.join(w.get('reasons',['unspecified'])) for field in ('qualityWarnings','continuationWarnings','artifactWarnings')
                       for w in question.get(field,[])})
    if question.get('answerAudit',{}).get('acceptedValue') is None:
        warnings = sorted(set(warnings) | {'answer-not-accepted'})
    screens=[]
    for field in ('question_regions','solution_regions'):
        for order,area in enumerate(question[field]):
            with Image.open(resolve_source(source, area['source'])) as im:
                box=[round(v*(im.width if i%2==0 else im.height)) for i,v in enumerate(area['box'])]
                screen=inspect_image(im.crop(box),fragment_context(question,field,order,im.size))
            screens.append(dict(field=field,part=order,source=area['source'],box=area['box'],**screen))
            if 'blank-image' in screen['warnings']:
                raise ValueError('blank reviewed fragment cannot be exported')
            warnings=sorted(set(warnings)|set(screen['warnings']))
    resolutions = review.get('resolutions', [])
    for code in warnings:
        matches = [r for r in resolutions if r.get('code') == code]
        if len(matches)!=1 or matches[0].get('outcome') != 'source-verified' or not str(matches[0].get('reason','')).strip():
            raise ValueError('unresolved audit warning: '+code)
    if not question['question_regions']:
        raise ValueError('required question image missing')
    required = question.get('explanationRequirement') != 'absent'
    if required and not question['solution_regions']:
        raise ValueError('required explanation image missing')
    if not required and not str(review.get('explanationAbsenceEvidence','')).strip():
        raise ValueError('explicit source evidence for absent explanation required')
    return dict(schema=1, **current, reviewFingerprint=review['fingerprint'],
        reviewedAnswer=decision['printed_answer'], requiredExplanation=required,
        sourceCompared=True, boundariesChecked=True, answerOwnershipChecked=True,
        reviewer=review['reviewer'], warningCodes=warnings, resolutions=resolutions,
        answerCorrection=review.get('answerCorrection'),
        explanationAbsenceEvidence=review.get('explanationAbsenceEvidence'),
        answerAudit=question.get('answerAudit'), qualityWarnings=question.get('qualityWarnings',[]),
        continuationWarnings=question.get('continuationWarnings',[]),
        artifactWarnings=question.get('artifactWarnings',[]), contentScreens=screens, automaticApproval=False)
