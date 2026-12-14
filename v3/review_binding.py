"""Bind explicit source review to current extraction, without auto approval."""
from v3.release_checks import ReviewSources, checked_pixels, printed, subject_name
import hashlib
import json
from v3.candidate_integrity import inspect_image, fragment_context


def binding(source, question, *, sources=None, metadata=None):
    sources = sources or ReviewSources(source)
    keys = ('page', 'number', 'col', 'question_regions', 'solution_regions',
            'answer_region', 'answer', 'answerAudit', 'qualityWarnings',
            'continuationWarnings', 'artifactWarnings', 'explanationRequirement',
            'validation_evidence', 'qualityNotes', 'recoveryHistory',
            'certificate', 'year', 'round', 'exam_round', 'subject')
    record = {k: question[k] for k in keys if k in question}
    # A crop's temporary output name is not its identity; source geometry is.
    for key in ('question_regions', 'solution_regions'):
        record[key] = [{k:v for k,v in r.items() if k != 'reviewCrop'}
                       for r in question[key]]
    hashes = {}
    for area in question['question_regions'] + question['solution_regions'] + question['answer_region']:
        name = area['source']
        sources.read(name, area.get('sourceSha256'), question.get('sourceHashes', {}).get(name))
        hashes[name] = sources.hashes[name]
    payload = dict(extraction=record, sourceHashes=hashes)
    if metadata is not None:
        payload['exam'] = metadata
    fingerprint = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode('utf8')).hexdigest()
    return dict(fingerprint=fingerprint, sourceHashes=hashes)


def approve(source, question, decision, *, sources=None, metadata=None):
    """Legacy decisions require their original completed review. Audit fields never downgrade."""
    sources = sources or ReviewSources(source)
    printed(decision.get('printed_answer'))
    subject_name(decision.get('subject'))
    if ('extractionReview' not in decision and not any(k in decision for k in ('reviewPolicy', 'sourceReviewAudit'))
            and not any(k in question for k in (
            'answerAudit', 'qualityWarnings', 'artifactWarnings', 'continuationWarnings',
            'reviewPolicy', 'sourceReviewAudit', 'explanationRequirement'))):
        if (decision.get('status') != 'REVIEWED_PASS' or decision.get('full_crop_validation') != 'completed'
                or not question.get('answer_region') or not question.get('question_regions')
                or not question.get('solution_regions')):
            raise ValueError('incomplete legacy review')
        return None
    review = decision.get('extractionReview', {})
    if not isinstance(review, dict):
        raise ValueError('invalid review record')
    if 'exam' in review and (not metadata or review['exam'] != metadata):
        raise ValueError('review exam mismatch')
    current = binding(source, question, sources=sources,
                      metadata=metadata if 'exam' in review else None)
    if review.get('fingerprint') != current['fingerprint']:
        raise ValueError('source review is missing, stale, or for a different extraction')
    if not all(review.get(k) is True for k in ('sourceCompared','boundariesChecked','answerOwnershipChecked')):
        raise ValueError('explicit source, boundaries and ownership review required')
    if not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip():
        raise ValueError('reviewer required')
    printed(review.get('printedAnswer'))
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
            with sources.image(area['source'], current['sourceHashes'][area['source']]) as im:
                box = checked_pixels(area, im.size)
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
        exam=metadata if 'exam' in review else None,
        sourceCompared=True, boundariesChecked=True, answerOwnershipChecked=True,
        reviewer=review['reviewer'], warningCodes=warnings, resolutions=resolutions,
        answerCorrection=review.get('answerCorrection'),
        explanationAbsenceEvidence=review.get('explanationAbsenceEvidence'),
        answerAudit=question.get('answerAudit'), qualityWarnings=question.get('qualityWarnings',[]),
        continuationWarnings=question.get('continuationWarnings',[]),
        artifactWarnings=question.get('artifactWarnings',[]), contentScreens=screens, automaticApproval=False)
