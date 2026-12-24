"""Export search weights only, with no database or user records."""
import csv
from CareDesk.caredesk.rag_engine import HybridRunbookRAG, _ALIASES, _STOPWORDS
from CareDesk.router import ADMIN, ISSUE

def index():
    with open('CareDesk/data/clinical_runbooks_16.csv') as f:
        engine = HybridRunbookRAG(list(csv.DictReader(f)))
    docs = [dict(tf=engine.tfs[i],len=engine.doc_lens[i],topic=sorted(engine.topics[i]),
                 norm=engine.doc_tfidf_norms[i],id=r['sop_id']) for i,r in enumerate(engine.runbooks)]
    return engine, dict(docs=docs,average=engine.avg_len,bm=engine.idf_bm25,idf=engine.idf_tfidf,
                        admin=ADMIN.pattern,issue=ISSUE.pattern,alias=_ALIASES,stop=sorted(_STOPWORDS),
                        ignore='in on at to an is by as it be my me of up no do we if so'.split())
