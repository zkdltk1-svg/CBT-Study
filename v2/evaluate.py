"""Source-coordinate reference evaluation. Unlabelled material has no accuracy score."""
import json
import re
from pathlib import Path
from bank import ROOT,save_json


def intersection(box1,box2):
    a,b,c,d=box1;x,y,r,s=box2
    return max(0,min(c,r)-max(a,x))*max(0,min(d,s)-max(b,y))


def iou(one,two):
    area=lambda b:(b[2]-b[0])*(b[3]-b[1])
    overlap=intersection(one,two)
    return overlap/max(1e-10,area(one)+area(two)-overlap)


def canonical(value,key):
    text=re.sub(r'\s+','',str(value))
    if key=='round':
        text=re.sub(r'^제(?=\d)','',text)
        text=re.sub(r'(?<!\d)0+(\d+)(?=월|회)',lambda m:str(int(m[1])),text)
    return text


def evaluate(reference,predicted,exclude_pages=()):
    excluded=set(exclude_pages)
    truth=[q for q in reference if not ({p for p,_ in q['areas']+q['solutions']} & excluded)]
    pages={q['page'] for q in truth}
    candidates=[q for q in predicted if q['page'] in pages]
    matches=[];used=set()
    for expected in truth:
        possible=[(index,q) for index,q in enumerate(candidates) if index not in used and q['number']==expected['number'] and q['page']==expected['page']]
        if not possible:continue
        index,actual=max(possible,key=lambda v:iou(expected['areas'][0][1],v[1]['areas'][0][1]))
        # Number + overlapping source location; identity alone can match a spurious note.
        if iou(expected['areas'][0][1],actual['areas'][0][1])<.1:continue
        used.add(index)
        same_answer=actual['answer']['kind']==expected['answer']['kind'] and actual['answer']['ids']==expected['answer']['ids']
        same_geometry=len(actual['areas'])==len(expected['areas']) and all(p==sp and iou(b,sb)>=.95 for (p,b),(sp,sb) in zip(actual['areas'],expected['areas']))
        same_explanation=len(actual['solutions'])==len(expected['solutions']) and all(p==sp and iou(b,sb)>=.95 for (p,b),(sp,sb) in zip(actual['solutions'],expected['solutions']))
        meta={k:canonical(actual.get(k),k)==canonical(expected.get(k),k) for k in ('year','round','subject')}
        same_metadata=all(meta.values())
        matches.append(dict(referenceId=expected['id'],predictedId=actual['id'],page=expected['page'],number=expected['number'],
                            answer=same_answer,geometry=same_geometry,explanation=same_explanation,metadata=same_metadata,
                            actualAnswer=actual['answer'],sourceAnswer=expected['answer'],metadataFields=meta))
    total=len(truth);detected=len(matches);approved=sum(q['status']=='ready' for q in candidates)
    return dict(referenceCount=total,candidateCount=len(candidates),matched=detected,missing=total-detected,
        unmatchedCandidates=len(candidates)-detected,approved=approved,held=len(candidates)-approved,
        detectionRecall=detected/total if total else None,
        detectionPrecision=detected/len(candidates) if candidates else None,
        answerCorrect=sum(m['answer'] for m in matches),answerAccuracyOverAllReference=sum(m['answer'] for m in matches)/total if total else None,
        regionCorrect=sum(m['geometry'] for m in matches),explanationCorrect=sum(m['explanation'] for m in matches),
        metadataCorrect=sum(m['metadata'] for m in matches),
        yearCorrect=sum(m['metadataFields']['year'] for m in matches),
        roundCorrect=sum(m['metadataFields']['round'] for m in matches),
        subjectCorrect=sum(m['metadataFields']['subject'] for m in matches),
        autoApprovalRate=approved/len(candidates) if candidates else 0,
        registrationOverAllReference=approved/total if total else 0,details=matches,
        scope='existing legacy source-checked references; excludes landmark training pages; not fresh 100-200 item holdout',
        imagePreservationAccuracy=None,answerExposureCount=None)


def main():
    legacy=json.loads((ROOT/'private/work/Fire-Electric-20220305.json').read_text(encoding='utf8'))
    folder=ROOT/'private/v2'/legacy['pdfId'][:16]
    project=json.loads((folder/'project.json').read_text(encoding='utf8'))
    report=evaluate(legacy['questions'],project['questions'],[328])
    save_json(folder/'reference-evaluation.json',report)
    print({k:v for k,v in report.items() if k!='details'})

if __name__=='__main__':main()
