"""Local synthetic runbook search. No ticket database, user accounts or query logs."""
import csv,time
from pathlib import Path
from threading import Lock
from collections import deque
from fastapi import FastAPI,Query
from fastapi.responses import FileResponse
from CareDesk.caredesk.rag_engine import HybridRunbookRAG
from CareDesk.router import route

root=Path(__file__).resolve().parent
with open(root/'CareDesk/data/clinical_runbooks_16.csv') as f:
    engine=HybridRunbookRAG(list(csv.DictReader(f)))
app=FastAPI(title='Runbook routing lab')
lock=Lock()
events=deque(maxlen=500)

@app.get('/')
def index():
    return FileResponse(root/'portfolio.html')

@app.get('/health')
def health():
    return dict(ready=len(engine.runbooks)==16,runbooks=len(engine.runbooks))

@app.get('/metrics')
def metrics():
    with lock:
        values=list(events)
    n=len(values)
    return dict(window=n,declined=sum(x[0] for x in values),
                p95_ms=round(sorted(x[1] for x in values)[(95*n-1)//100],4) if n else None)

@app.get('/search')
def search(q:str=Query(min_length=2,max_length=180)):
    start=time.perf_counter_ns()
    hits=route(engine,q)
    with lock:
        events.append((not hits,(time.perf_counter_ns()-start)/1e6))
    return dict(matches=[h['citation'] for h in hits])
