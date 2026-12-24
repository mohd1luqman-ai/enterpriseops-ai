"""CareDesk v3.1 Hybrid Clinical Runbook RAG: Okapi BM25 + TF-IDF Cosine + RRF Fusion."""
from __future__ import annotations
import math
import re
from collections import Counter
from typing import Dict, List, Tuple

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "have", "has",
    "not", "but", "can", "into", "when", "will", "then", "than", "also", "all", "its", "one", "per",
}


# Domain vocabulary tuned on the development challenge, not held-out data.
_ALIASES = {"bracelet":"wristband","ransom":"ransomware","charting":"ehr",
            "admissions":"adt","prescription":"order","prints":"printer",
            "labels":"label","xray":"dicom","meds":"medication"}

def tokenize(text: str) -> List[str]:
    toks = re.findall(r"[a-z0-9]+", text.lower())
    return [_ALIASES.get(t,t) for t in toks if len(t) > 1 and t not in _STOPWORDS]


class HybridRunbookRAG:
    def __init__(self, runbooks: List[Dict], k1: float = 1.5, b: float = 0.75, rrf_k: int = 60):
        self.runbooks = list(runbooks)
        self.k1 = k1
        self.b = b
        self.rrf_k = rrf_k
        self.n_docs = len(runbooks)
        self.doc_tokens = [tokenize(f"{r['title']} {r['category']} {r['keywords']} {r['steps']}") for r in runbooks]
        self.topics = [set(tokenize(" ".join((r["title"], r["category"], r["keywords"])))) for r in runbooks]
        self.doc_lens = [len(t) for t in self.doc_tokens]
        self.avg_len = sum(self.doc_lens) / max(1, self.n_docs)
        self.tfs = [Counter(t) for t in self.doc_tokens]
        df: Counter = Counter()
        for tf in self.tfs:
            for term in tf:
                df[term] += 1
        self.df = df
        self.idf_bm25 = {t: math.log(1.0 + (self.n_docs - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.idf_tfidf = {t: math.log((1.0 + self.n_docs) / (1.0 + c)) + 1.0 for t, c in df.items()}
        self.doc_tfidf_norms = []
        self.doc_tfidf_vecs = []
        for tf in self.tfs:
            vec = {t: (1.0 + math.log(f)) * self.idf_tfidf.get(t, 0.0) for t, f in tf.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.doc_tfidf_vecs.append(vec)
            self.doc_tfidf_norms.append(norm)

    def score_bm25(self, query: str) -> List[float]:
        q_toks = tokenize(query)
        scores = []
        for i, tf in enumerate(self.tfs):
            s = 0.0
            dl = self.doc_lens[i]
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / max(1.0, self.avg_len)))
            for term in q_toks:
                f = tf.get(term, 0)
                if f > 0:
                    s += self.idf_bm25.get(term, 0.0) * (f * (self.k1 + 1.0)) / (f + denom_norm)
            scores.append(s)
        return scores

    def score_tfidf_cosine(self, query: str) -> List[float]:
        q_tf = Counter(tokenize(query))
        q_vec = {t: (1.0 + math.log(f)) * self.idf_tfidf.get(t, 0.0) for t, f in q_tf.items() if t in self.idf_tfidf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0.0:
            return [0.0] * self.n_docs
        scores = []
        for d_vec, d_norm in zip(self.doc_tfidf_vecs, self.doc_tfidf_norms):
            dot = sum(val * d_vec.get(t, 0.0) for t, val in q_vec.items())
            scores.append(dot / (q_norm * d_norm))
        return scores

    def search(self, query: str, top_k: int = 3, mode: str = "hybrid_rrf") -> List[Dict]:
        bm = self.score_bm25(query)
        tf = self.score_tfidf_cosine(query)
        if mode == "bm25":
            order = sorted(range(self.n_docs), key=lambda i: bm[i], reverse=True)
            final = bm
        elif mode == "tfidf":
            order = sorted(range(self.n_docs), key=lambda i: tf[i], reverse=True)
            final = tf
        else:
            # Reciprocal Rank Fusion (k=60)
            bm_ranks = {idx: r + 1 for r, idx in enumerate(sorted(range(self.n_docs), key=lambda i: bm[i], reverse=True))}
            tf_ranks = {idx: r + 1 for r, idx in enumerate(sorted(range(self.n_docs), key=lambda i: tf[i], reverse=True))}
            final = [1.0 / (self.rrf_k + bm_ranks[i]) + 1.0 / (self.rrf_k + tf_ranks[i]) for i in range(self.n_docs)]
            order = sorted(range(self.n_docs), key=lambda i: final[i], reverse=True)

        results = []
        # Require a topic match or corroboration from two distinct procedure terms.
        terms = set(tokenize(query)) - set("in on at to an is by as it be my me of up no do we if so".split())
        order = [i for i in order if terms & self.topics[i] or len(terms.intersection(self.tfs[i])) >= 2]
        for i in order[:top_k]:
            rb = self.runbooks[i]
            results.append({
                "sop_id": rb["sop_id"],
                "title": rb["title"],
                "version": rb["version"],
                "category": rb["category"],
                "approved_by": rb["approved_by"],
                "score": round(final[i], 5),
                "bm25": round(bm[i], 4),
                "tfidf_cosine": round(tf[i], 4),
                "citation": f"[{rb['sop_id']} v{rb['version']} — {rb['title']}]",
                "snippet": rb["steps"][:180] + ("..." if len(rb["steps"]) > 180 else ""),
            })
        return results

    def evaluate(self, eval_queries: List[Tuple[str, str]]) -> Dict:
        """Compute Recall@1, Recall@3, and MRR across BM25, TF-IDF, and Hybrid RRF."""
        out = {}
        for mode in ("bm25", "tfidf", "hybrid_rrf"):
            r1 = r3 = 0
            rr_sum = 0.0
            for q, expected_sop in eval_queries:
                hits = [h["sop_id"] for h in self.search(q, top_k=len(self.runbooks), mode=mode)]
                if hits and hits[0] == expected_sop:
                    r1 += 1
                if expected_sop in hits[:3]:
                    r3 += 1
                if expected_sop in hits:
                    rr_sum += 1.0 / (hits.index(expected_sop) + 1)
            n = max(1, len(eval_queries))
            out[mode] = {"queries": n, "recall_at_1": round(r1 / n, 4), "recall_at_3": round(r3 / n, 4), "mrr": round(rr_sum / n, 4)}
        return out
