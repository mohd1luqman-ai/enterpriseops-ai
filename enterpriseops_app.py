"""New, standalone governed HR demo; separate from the existing CRM/MCP version."""
import base64, hashlib, hmac, json, math, os, re, secrets, sqlite3, time
from collections import Counter
from contextlib import contextmanager
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="EnterpriseOps HR governance reference")
SECRET = os.environ.get("ENTERPRISEOPS_SECRET")
if not SECRET:
    SECRET = secrets.token_hex(32)  # local single-process demo only
KEY = SECRET.encode()
DB = os.environ.get("ENTERPRISEOPS_DB", "hr_demo.sqlite3")
EMPLOYEES = {"employee-1":("EMPLOYEE","manager-1"),"manager-1":("MANAGER",None)}
POLICIES = {"NX-HR-101":"Annual leave is 24 days. Requests exceeding two consecutive days require line manager approval. Self approval is prohibited.","NX-SEC-401":"Restrict actions by role. Audit changes. Do not bypass approval.","NX-FIN-309":"Expense policies require designated approvers; expense operations are not implemented in this demo."}

def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")

def dec(value):
    return base64.urlsafe_b64decode(value+"="*(-len(value)%4))

def issue_demo_token(subject, ttl=3600):
    role=EMPLOYEES[subject][0]
    header=b64(json.dumps({"alg":"HS256","typ":"JWT"}).encode())
    payload=b64(json.dumps({"sub":subject,"role":role,"iat":int(time.time()),"exp":int(time.time())+ttl}).encode())
    signing=f"{header}.{payload}"
    return signing+"."+b64(hmac.digest(KEY,signing.encode(),"sha256"))

def actor(authorization: str = Header(default="")):
    try:
        token=authorization.removeprefix("Bearer ")
        if token==authorization: raise ValueError()
        h,p,s=token.split(".")
        if json.loads(dec(h)).get("alg")!="HS256": raise ValueError()
        if not hmac.compare_digest(dec(s),hmac.digest(KEY,f"{h}.{p}".encode(),"sha256")): raise ValueError()
        claims=json.loads(dec(p)); subject=claims["sub"]
        if claims["exp"]<=time.time() or claims["iat"]>time.time() or EMPLOYEES[subject][0]!=claims["role"]: raise ValueError()
        return subject
    except Exception: raise HTTPException(401,"Invalid demo token") from None

def tokens(text): return re.findall(r"[a-z0-9]+",text.lower())

def retrieve(query):
    q=set(tokens(query)); docs={k:tokens(v) for k,v in POLICIES.items()}
    avg=sum(map(len,docs.values()))/len(docs); ranked=[]
    for key,doc in docs.items():
        counts=Counter(doc); score=0.0
        for term in q:
            df=sum(term in d for d in docs.values()); tf=counts[term]
            if tf:
                idf=math.log(1+(len(docs)-df+.5)/(df+.5))
                score+=idf*tf*2.5/(tf+1.5*(.25+.75*len(doc)/avg))
        if score: ranked.append((score,key))
    if not ranked:return {"supported":False,"citations":[],"answer":"No matching policy."}
    score,key=max(ranked)
    return {"supported":True,"citations":[key],"answer":POLICIES[key],"score":round(score,4)}

@contextmanager
def db():
    conn=sqlite3.connect(DB,timeout=10)
    try:
        conn.executescript("CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, employee TEXT, days INTEGER, status TEXT);CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor TEXT, action TEXT, request_id TEXT);")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback();raise
    finally: conn.close()

class Leave(BaseModel):
    days:int=Field(ge=1,le=24)

from fastapi import Depends
@app.get("/health")
def health():return {"status":"ok"}

@app.get("/rag/query")
def query(q:str, who:str=Depends(actor)):return retrieve(q)

@app.post("/leave")
def leave(body:Leave, who:str=Depends(actor)):
    if EMPLOYEES[who][0]!="EMPLOYEE":raise HTTPException(403,"Employee only")
    rid=secrets.token_hex(12); status="PENDING_APPROVAL" if body.days>2 else "REGISTERED"
    with db() as c:
        c.execute("INSERT INTO requests VALUES(?,?,?,?)",(rid,who,body.days,status))
        c.execute("INSERT INTO audit(actor,action,request_id) VALUES(?,?,?)",(who,"request",rid))
    return {"id":rid,"status":status}

@app.post("/leave/{rid}/approve")
def approve(rid:str,who:str=Depends(actor)):
    with db() as c:
        row=c.execute("SELECT employee,status FROM requests WHERE id=?",(rid,)).fetchone()
        if not row:raise HTTPException(404,"Unknown request")
        if who==row[0] or EMPLOYEES[row[0]][1]!=who or EMPLOYEES[who][0]!="MANAGER":raise HTTPException(403,"Line manager only")
        changed=c.execute("UPDATE requests SET status='APPROVED' WHERE id=? AND status='PENDING_APPROVAL'",(rid,)).rowcount
        if changed!=1:raise HTTPException(409,"Not pending")
        c.execute("INSERT INTO audit(actor,action,request_id) VALUES(?,?,?)",(who,"approve",rid))
    return {"id":rid,"status":"APPROVED"}
