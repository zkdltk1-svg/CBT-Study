"""Conservative geometry extraction; OCR text is never the displayed question."""
import re
import uuid
from bank import question


def column_rows(rows,left,right):
    output=[]
    for index,row in enumerate(rows):
        words=[w for w in row.get('words',[]) if left <= (w['box'][0]+w['box'][2])/2 < right]
        if words:
            words.sort(key=lambda w:w['box'][0])
            output.append(dict(text=' '.join(w['text'] for w in words),
                box=[min(w['box'][0] for w in words),min(w['box'][1] for w in words),max(w['box'][2] for w in words),max(w['box'][3] for w in words)],
                words=words,engine=row.get('engine')))
        elif not row.get('words') and left<=row['box'][0]<right:output.append(row)
    return sorted(output,key=lambda r:(r['box'][1],r['box'][0]))


def metadata(rows,previous=None):
    result=dict(previous or {})
    result.setdefault('year','');result.setdefault('round','');result.setdefault('subject','')
    evidence=dict(result.get('_evidence',{}))
    for index,row in enumerate(rows):
        text=row['text'];y=row['box'][1]
        year=re.search(r'(20\d{2})\s*년?\s*(?:제\s*)?(\d)\s*회',text)
        date=re.search(r'(?<!\d)(\d{2}|20\d{2})\s*[.]\s*(\d{1,2})\s*[.]?\s*(?:시행|기사)',text)
        if year and (y<.16 or '시행' in text):
            result.update(year=year[1],round=year[2]+'회');evidence['exam']=dict(text=text,box=row['box'])
        elif date and y<.16:
            value=int(date[1]);value=value+2000 if value<100 else value
            result.update(year=str(value),round=date[2]+'월 시행');evidence['exam']=dict(text=text,box=row['box'])
        if '과목' in text:
            subjects=['소방원론','소방전기일반','소방관계법규','소방전기시설의 구조 및 원리']
            nearby=[r['text'] for r in rows[index:index+4] if abs(r['box'][1]-y)<.05]
            compact=re.sub(r'\s','',' '.join(nearby))
            for subject in subjects:
                if re.sub(r'\s','',subject) in compact:
                    result['subject']=subject;evidence['subject']=dict(text=text,box=row['box'])
    result['_evidence']=evidence
    return result


def extract_page(n,result,page_info,profile,context=None,visual=()):
    rules=profile['rules'];rows=result['rows'];previous_context=dict(context or {})
    context=metadata(rows,previous_context)
    kind=profile['kind'];cols=page_info['columns'];gutter=page_info['gutter']
    if not rules.get('use_visual_landmarks',True):visual=()
    # A question-alignment vote can override the visual gutter hypothesis.
    aligned=[]
    for row in rows:
        if re.match(rules['question'],row['text']):aligned.append(row['box'][0])
    if kind=='choice' and any(x<.30 for x in aligned) and any(.48<x<.68 for x in aligned):cols=2
    if kind!='choice':cols=1
    divisions=[(0,gutter),(gutter,1)] if cols==2 else [(0,1)]
    found=[]
    for col,(left,right) in enumerate(divisions):
        lines=column_rows(rows,left,right);starts=[]
        for i,row in enumerate(lines):
            text=row['text'];x,y,r,b=row['box'];m=re.match(rules['question'],text)
            xlimit=rules.get('question_x_max_choice',.30) if kind=='choice' else rules.get('question_x_max_written',.18)
            if m and 0<int(m[1])<=150 and rules['minimum_y']<y<rules['maximum_y'] and (x-left)/(right-left)<xlimit and b-y>=rules.get('minimum_start_height',0):
                # Small equation lists and old-exam references are not question starts.
                if re.match(r'^\s*\d{1,2}[.]\d{2}',text):continue
                if kind!='choice' and re.match(r'^\s*\d+[)]',text):continue
                if '과목' in text:continue
                starts.append((i,int(m[1]),max(0,y-rules['crop_padding']),row))
        for j,(i,num,y,start) in enumerate(starts):
            end=starts[j+1][2] if j+1<len(starts) else rules['maximum_y']
            body=[r for r in lines if y<=r['box'][1]<end]
            markers=[r for r in body if re.match(rules['solution'],r['text']) and r['box'][1]>y+.008]
            visual_markers=[h for h in visual if h['kind']=='solution' and left<=h['box'][0]<right and y+.008<h['box'][1]<end]
            markers+= [dict(text='[source visual solution label]',box=h['box'],engine=h['engine']) for h in visual_markers]
            markers.sort(key=lambda r:r['box'][1])
            split=max(y+.01,markers[0]['box'][1]-rules['crop_padding']) if markers else end
            if min(end-y,split-y)<.014:continue
            meta={k:context.get(k,'') for k in ('year','round','subject')};meta['certificate']=profile['certificate']
            leading=[r for r in rows if r['box'][1]<.16 or
                     (r['box'][0]<left and cols==2) or
                     (left<=r['box'][0]<right and r['box'][1]<=y)]
            local=metadata(leading,previous_context)
            meta.update({k:local.get(k,'') for k in ('year','round','subject')})
            q=question(num,[n,[left,y,right,split]],meta)
            q['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,f"{profile['pdfId']}:{n}:{col}:{num}:{round(y,3)}"))
            q.update(type=kind,options=[1,2,3,4] if kind=='choice' else [],status='review')
            q['text']=' '.join(r['text'] for r in body if r['box'][1]<split)
            if markers:q['solutions']=[[n,[left,split,right,end]]]
            answers=[]
            for row in body:
                m=re.search(rules['answer'],row['text'])
                if m and row['box'][1]>=split:
                    token=m[1];value='①②③④⑤'.index(token)+1 if token in '①②③④⑤' else int(token)
                    answers.append(dict(value=value,page=n,box=row['box'],text=row['text'],engine=result['engine'],method='printed-answer'))
            # The printed answer label must be immediately left of a source digit glyph.
            visual_answers=[h for h in visual if h['kind']=='answer-label' and left<=h['box'][0]<right and split<h['box'][1]<end] if not rules.get('use_answer_pairs') else []
            for label in visual_answers:
                for glyph in visual:
                    if glyph['kind']=='choice' and 0<glyph['box'][0]-label['box'][2]<.018 and abs(glyph['box'][1]-label['box'][1])<.008:
                        answers.append(dict(value=glyph['value'],page=n,box=glyph['box'],text='[source answer label + digit glyph]',engine='opencv-template',method='printed-answer',score=glyph['score']))
            if rules.get('use_answer_pairs'):
                for hit in visual:
                    if hit['kind']=='answer-pair' and left<=hit['box'][0]<right and split<hit['box'][1]<end and hit['score']>=.90 and hit.get('classMargin',0)>=.025:
                        answers.append(dict(value=hit['value'],page=n,box=hit['box'],text='[printed source answer pair]',
                            engine='opencv-answer-pair',method='printed-answer',score=hit['score'],classMargin=hit['classMargin']))
            unique={a['value'] for a in answers}
            if kind!='choice' and markers:q['answer']=dict(kind='self',ids=[],page=n)
            elif len(unique)==1 and next(iter(unique)) in q['options']:q['answer']=dict(kind='single',ids=list(unique),page=n)
            subparts=[]
            for match in re.finditer(r'(?:^|\s)[(（]?(\d{1,2})[)）]\s*',q['text']):
                subparts.append(dict(number=int(match[1]),parentId=q['id'],evidence=match[0]))
            points=re.findall(r'[\[【(]\s*(\d{1,2})\s*점\s*[\]】)]',q['text'])
            if not points:
                points=[m[1] for r in rows if y<=r['box'][1]<split for m in [re.search(r'\[\s*(\d{1,2})\s*점\s*\]',r['text'])] if m]
            q.update(subquestions=subparts,points=int(points[0]) if len(points)==1 else None,
                provenance=dict(page=n,engine=result['engine'],profileVersion=profile['version'],
                    ruleIds=['question','solution','answer','columns'],start=start,answerEvidence=answers,
                    metadataEvidence=local.get('_evidence',{}),native=result['native'],
                    coordinateTransform=dict(rotation=result.get('rotation',0)),
                    boundaryVerified=False,continuationPossible=not markers and j==len(starts)-1,
                    visualEvidence=[h for h in visual if left<=h['box'][0]<right and y<=h['box'][1]<end],
                    choicesObserved=sorted(set(['①②③④⑤'.index(t)+1 for t in re.findall('[①②③④⑤]',q['text'])]+
                        [h['value'] for h in visual if h['kind']=='choice' and left<=h['box'][0]<right and y<=h['box'][1]<split]))))
            found.append(q)
    return found,context
