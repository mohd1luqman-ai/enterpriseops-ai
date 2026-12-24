"""Offline retrieval challenge and ticket snapshot. Run from repository root."""
import json, tempfile, shutil
from pathlib import Path
import pandas as pd
from caredesk.database import CareDeskDB
from caredesk.rag_engine import HybridRunbookRAG

def main(source='challenge', prefix=''):
    data=Path('data')
    with tempfile.TemporaryDirectory() as folder:
        db=CareDeskDB(shutil.copy(data/'caredesk_v31.db',folder))
        conn=db.connect()
        books=[dict(row) for row in conn.execute('SELECT * FROM runbooks ORDER BY sop_id')]
        tickets=pd.read_sql_query('SELECT * FROM tickets',conn)
        conn.close()
        drill=db.run_backup_and_restore_drill(folder)
        assert drill['audit_chain_ok'] and drill['integrity_check']=='ok' and drill['ticket_count']==len(tickets)
    rag=HybridRunbookRAG(books)
    queries=json.loads((data/f'{source}.json').read_text())
    labeled=[(q,k) for q,k in queries if k]
    scores=rag.evaluate(labeled)
    details=[]
    for q,k in queries:
        hits=[h['sop_id'] for h in rag.search(q,16)]
        details.append(dict(query=q,expected=k,first=hits[0] if hits else None,rank=hits.index(k)+1 if k in hits else None,correct=(hits[0] if hits else None)==k))
    ood=[d for d in details if d['expected'] is None]
    times=pd.read_csv(data/'tickets_120_redacted.csv')[['ticket_id','response_elapsed_min','resolution_elapsed_min','phi_redactions']]
    tickets=tickets.merge(times,on='ticket_id',validate='one_to_one')
    assert len(tickets)==drill['ticket_count']
    def stats(t):
        done=t[t.resolved_at.notna()]
        return dict(total=len(t),completed=len(done),response_met=int((t.response_breached==0).sum()),
                    completed_met=int((done.resolution_breached==0).sum()),snapshot_unbreached=int((t.resolution_breached==0).sum()),
                    first_contact=int(done.fcr_resolved.sum()), escalated=int((t.escalation_level>0).sum()),
                    redactions=int(t.phi_redactions.sum()),mtta=round(t.response_elapsed_min.mean(),2),
                    mttr=round(done.resolution_elapsed_min.mean(),2))
    summary=dict(all=stats(tickets),priority={k:stats(t) for k,t in tickets.groupby('priority')},
                 retrieval=scores,unanswerable=len(ood),abstained=sum(d['correct'] for d in ood),
                 restore={k:drill[k] for k in ('audit_entries_verified','ticket_count','integrity_check','audit_chain_ok')})
    for name,obj in [('results',summary),('rankings',details)]:
        (data/f'{prefix}{name}.json').write_text(json.dumps(obj,indent=2,allow_nan=False))
    print(summary)
if __name__=='__main__':
    main()
    main('check','check_')
