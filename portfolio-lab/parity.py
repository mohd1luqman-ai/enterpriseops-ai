"""Compare both search modes with Python on all four synthetic query sets."""
import subprocess,json
from pathlib import Path
from browser_index import index
from CareDesk.router import route
root=Path('CareDesk/data')
queries=[q for name in ('challenge','check','followup') for q,_ in json.loads((root/(name+'.json')).read_text())]
queries += (root/'stress.txt').read_text().strip().replace('\n','|').split('|')
assert len(queries)==222
r,model=index()
cases=[]
for q in queries:
    for enabled in (False,True):
        matches=route(r,q) if enabled else r.search(q)
        cases.append([q,enabled,[v['sop_id'] for v in matches]])
script="""
const retrieve=require('./search.js');
const {model,cases}=JSON.parse(require('fs').readFileSync(0,'utf8'));
for (const [q,mode,expected] of cases) {
  require('assert').deepStrictEqual(retrieve(q,model,mode),expected,q);
}
console.log(cases.length+' ranked outputs match');
"""
subprocess.run(['node','-e',script],input=json.dumps(dict(model=model,cases=cases)),text=True,check=True)
