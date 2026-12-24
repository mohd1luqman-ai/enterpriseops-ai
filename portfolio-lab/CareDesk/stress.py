"""Fixed synthetic stress set. Rows 1–16 correspond to the numbered SOPs."""
import csv,json,time,statistics
from pathlib import Path
from caredesk.rag_engine import HybridRunbookRAG

def cases():
    lines=Path('data/stress.txt').read_text().splitlines()
    return [(q,f'SOP-{i:03}' if i<=16 else None) for i,line in enumerate(lines,1) for q in line.split('|')]

def engine():
    with open('data/clinical_runbooks_16.csv') as f:
        return HybridRunbookRAG(list(csv.DictReader(f)))

def main():
    r=engine()
    qs=cases()
    assert len(set(q for q,k in qs))==len(qs)==120
    rows=[]
    for q,k in qs:
        hits=r.search(q,3)
        ids=[h['sop_id'] for h in hits]
        rows.append(dict(query=q,expected=k,first=ids[0] if ids else None,rank=ids.index(k)+1 if k in ids else None))
    summary=r.evaluate([(q,k) for q,k in qs if k])
    summary.update(total=len(qs),rejected=sum(d['expected']==d['first']==None for d in rows),unrelated=24)
    Path('data/stress.json').write_text(json.dumps(dict(summary=summary,rows=rows),indent=2))
    print(summary)
    elapsed=[]
    for _ in range(5):
        for q,k in qs:
            start=time.perf_counter_ns()
            r.search(q)
            elapsed.append((time.perf_counter_ns()-start)/1e6)
    timing=dict(searches=len(elapsed),p50_ms=statistics.median(elapsed),p95_ms=sorted(elapsed)[569])
    Path('data/local_timing.json').write_text(json.dumps(timing))
    print(timing)
if __name__=='__main__':
    main()
