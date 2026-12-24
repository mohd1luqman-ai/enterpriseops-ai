"""Demo routing layer, developed on stress.txt. Does not alter the base API."""
import re,json
from pathlib import Path

ADMIN=re.compile(r'\b(buy|purchase|reimbursement|parking|cafeteria|coffee|stationery|hiring|vacanc\w*|on duty|reserve|conference|wallpaper|background image|chair|payroll|salary|expenses|payslip|tax|shuttle|booking|recruit\w*|invoice|lunch|leave balance|holiday|rent|rental|refund|training dates)\b',re.I)
ISSUE=re.compile(r'\b(error|broken|stuck|fails?|failed|failure|offline|malware|ransomware|frozen|locked|missing|timeout|unavailable|delayed|blank|misaligned|disconnected|crash\w*)\b',re.I)
def route(r,q):
    if ADMIN.search(q) and not ISSUE.search(q):
        return []
    return r.search(q,3)

def main():
    from stress import cases,engine
    r=engine()
    report={}
    for name,qs in [('stress_dev',cases()),('followup',json.loads(Path('data/followup.json').read_text()))]:
        rows=[]
        for q,k in qs:
            a,b=r.search(q),route(r,q)
            rows.append(dict(query=q,expected=k,original=a[0]['sop_id'] if a else None,routed=b[0]['sop_id'] if b else None))
        stats={key:dict(correct=sum(x[key]==x['expected'] and x['expected'] is not None for x in rows),
            rejected=sum(x[key] is None and x['expected'] is None for x in rows)) for key in ('original','routed')}
        report[name]=dict(stats=stats,rows=rows)
        print(name,stats)
    Path('data/router.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':
    main()
