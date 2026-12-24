"""Calibrate minimum cosine on the original 50 development examples only."""
import json
from pathlib import Path
from stress import cases,engine

def features(r,qs):
    for q,expected in qs:
        hits=r.search(q,3)
        yield (q,expected,hits[0]['sop_id'] if hits else None,hits[0]['tfidf_cosine'] if hits else 0.)

def score(rows,t):
    pos=[first==k and cosine>=t for _,k,first,cosine in rows if k]
    neg=[not first or cosine<t for _,k,first,cosine in rows if not k]
    return dict(correct=sum(pos),supported=len(pos),rejected=sum(neg),unsupported=len(neg),
                balanced=(sum(pos)/len(pos)+sum(neg)/len(neg))/2)

def calibrate(rows):
    return max([i/100 for i in range(51)],key=lambda t:score(rows,t)['balanced'])

def main():
    r=engine()
    dev=list(features(r,json.loads(Path('data/challenge.json').read_text())))
    threshold=calibrate(dev)
    results={'threshold':threshold}
    for label,rows in [('development',dev),('check',list(features(r,json.loads(Path('data/check.json').read_text())))),('stress',list(features(r,cases())))]:
        results[label]=dict(original=score(rows,0),candidate=score(rows,threshold))
    # Exploratory cross-validation after the baseline revealed false positives.
    # Hold out one paraphrase per topic and four negatives in every fold.
    rows=list(features(r,cases()))
    predictions=[]
    thresholds=[]
    for fold in range(6):
        train=[v for i,v in enumerate(rows) if i%6!=fold]
        t=calibrate(train)
        thresholds.append(t)
        for i,(q,k,first,cosine) in enumerate(rows):
            if i%6==fold:
                predictions.append((q,k,first if cosine>=t else None,cosine))
    results['cross_validation']=dict(thresholds=thresholds,summary=score(predictions,0),predictions=predictions)
    print(thresholds,score(predictions,0))
    Path('data/gate.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__':
    main()
