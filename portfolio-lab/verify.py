import subprocess,sys,json
from pathlib import Path
def run(folder,*args):
    print(folder,*args,flush=True)
    subprocess.run([sys.executable,*args],cwd=folder,check=True)
if not Path("CareDesk/data/caredesk_v31.db").exists():
    run("CareDesk","fixtures.py")
for name,extra in [('CareDesk',['stress','gate','router']),('StrataChart',['history'])]:
    run(name,'-m','unittest','discover','-s','tests','-v')
    for script in ['evaluate']+extra:
        run(name,script+'.py')
run('.','-m','unittest','test_app','-v')
def read(p):
    return json.loads(Path(p).read_text())
if read('StrataChart/data/monthly.json')['rows']!=1056:
    raise RuntimeError('Incomplete time series')
summary=read('CareDesk/data/stress.json')['summary']
if summary['hybrid_rrf']['recall_at_1']<.875 or summary['rejected']<13:
    raise RuntimeError('Retrieval regression')
if not read('CareDesk/data/check_results.json')['restore']['audit_chain_ok']:
    raise RuntimeError('Restore check failed')
print('Evaluation gates passed')
