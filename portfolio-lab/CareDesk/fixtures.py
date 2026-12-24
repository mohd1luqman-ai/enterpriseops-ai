"""Build disposable local test data without copying any user or ticket records."""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from caredesk.database import CareDeskDB

def build():
    db_path=Path('data/caredesk_v31.db')
    if db_path.exists():
        raise FileExistsError('Use a fresh checkout to generate fixtures.')
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    db=CareDeskDB(db_path)
    db.init_schema()
    conn=db.connect()
    with open('data/clinical_runbooks_16.csv') as f:
        books=list(csv.DictReader(f))
    with conn,open('data/tickets_120_redacted.csv','x',newline='') as f:
        out=csv.writer(f)
        out.writerow(['ticket_id','response_elapsed_min','resolution_elapsed_min','phi_redactions'])
        for i in range(1,13):
            name=f'sample{i:03}'
            role='end_user' if i<=6 else 'tier1_agent'
            conn.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (f'USR-{i:03}',name,name,'Sandbox',role,name+'@example.invalid','','','',1,0,start.isoformat()))
        policies=[(10,30),(30,120),(120,480),(480,2880)]
        for n,(r,s) in enumerate(policies,1):
            conn.execute('INSERT INTO sla_policies VALUES(?,?,?,?,?,?,?)',(f'P{n}','Demo',r,s,0.8,1,'[]'))
        for b in books:
            conn.execute('INSERT INTO runbooks VALUES(?,?,?,?,?,?,?,?)',(*b.values(),start.isoformat()))
        for j in range(120):
            ticket=f'CD-2026-{j+1:04}'
            user=f'USR-{j%6+1:03}'
            b=books[j%16]
            t=start+timedelta(hours=j)
            ack=1+(j*7)%36
            duration=ack+5+(j*13)%160
            r,s=policies[j%4]
            fields=dict(ticket_id=ticket,requester_id=user,assignee_id='USR-007',department='Sandbox',
                category=b['category'],priority=f'P{j%4+1}',status='resolved',title_redacted=b['title'],
                description_redacted='Generated fixture',phi_redaction_counts_json='{}',matched_sop_id=b['sop_id'],
                fcr_resolved=int(j%3!=0),created_at=t.isoformat(),first_response_at=(t+timedelta(minutes=ack)).isoformat(),
                resolved_at=(t+timedelta(minutes=duration)).isoformat(),response_breached=int(ack>r),resolution_breached=int(duration>s))
            conn.execute('INSERT INTO tickets ('+','.join(fields)+') VALUES ('+','.join('?' for _ in fields)+')',tuple(fields.values()))
            db.append_audit(conn,user,'CREATE','ticket',ticket,{},t.isoformat())
            out.writerow([ticket,ack,duration,0])
    conn.close()
if __name__=='__main__':
    build()
