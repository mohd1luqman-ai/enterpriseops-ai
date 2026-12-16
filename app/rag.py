import time
from pathlib import Path
from typing import Any
import chromadb
from app.config import settings


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
    normalized = " ".join(text.split())
    if not normalized:
        return []
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Require chunk_size > 0 and 0 <= overlap < chunk_size")
    chunks: list[str] = []
    step = chunk_size - overlap
    for idx in range(0, len(normalized), step):
        piece = normalized[idx : idx + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if idx + chunk_size >= len(normalized):
            break
    return chunks


class HybridKnowledgeBase:
    def __init__(self, chroma_path: str = settings.chroma_path, collection_name: str = settings.collection_name):
        Path(chroma_path).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=chroma_path)
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def _retry(self, fn):
        last_error: Exception | None = None
        for attempt in range(1, settings.max_retries + 1):
            try:
                return fn()
            except Exception as exc:
                last_error = exc
                if attempt < settings.max_retries:
                    time.sleep(settings.retry_backoff_sec * attempt)
        raise RuntimeError(f"Vector store error after {settings.max_retries} attempts: {last_error}")

    def upsert_document(self, doc_id: str, text: str, category: str = "sop") -> dict[str, Any]:
        chunks = chunk_text(text)
        if not chunks:
            raise ValueError("Cannot index empty document.")
        self.delete_document(doc_id)
        ids = [f"{doc_id}::c{i}" for i in range(len(chunks))]
        metadatas = [
            {"doc_id": doc_id, "category": category, "chunk_index": i}
            for i in range(len(chunks))
        ]
        self._retry(lambda: self.collection.upsert(ids=ids, documents=chunks, metadatas=metadatas))
        return {"doc_id": doc_id, "category": category, "chunks_indexed": len(chunks)}

    def delete_document(self, doc_id: str) -> dict[str, Any]:
        existing = self._retry(lambda: self.collection.get(where={"doc_id": doc_id}, include=[]))
        ids = existing.get("ids", [])
        if ids:
            self._retry(lambda: self.collection.delete(ids=ids))
        return {"doc_id": doc_id, "deleted_chunks": len(ids)}

    def list_documents(self) -> list[dict[str, Any]]:
        data = self._retry(lambda: self.collection.get(include=["metadatas"]))
        summary: dict[str, dict[str, Any]] = {}
        for meta in data.get("metadatas", []):
            did = meta.get("doc_id", "unknown")
            item = summary.setdefault(
                did, {"doc_id": did, "category": meta.get("category", "general"), "chunk_count": 0}
            )
            item["chunk_count"] += 1
        return list(summary.values())

    def hybrid_search(
        self,
        query: str,
        top_k: int = 3,
        category: str | None = None,
        threshold: float = settings.relevance_threshold,
    ) -> dict[str, Any]:
        if not query.strip():
            raise ValueError("Search query cannot be empty.")
        where_filter = {"category": category} if category else None
        count = self.collection.count()
        if count == 0:
            return {"grounded": False, "reason": "Knowledge base is empty.", "sources": []}
        raw = self._retry(
            lambda: self.collection.query(
                query_texts=[query],
                n_results=min(count, max(top_k * 3, 6)),
                where=where_filter,
                include=["documents", "metadatas", "distances"],
            )
        )
        docs = raw.get("documents", [[]])[0]
        metas = raw.get("metadatas", [[]])[0]
        dists = raw.get("distances", [[]])[0]
        q_tokens = set(query.lower().split())

        ranked: list[dict[str, Any]] = []
        for doc_text, meta, dist in zip(docs, metas, dists):
            sim = max(0.0, min(1.0, 1.0 - float(dist)))
            d_tokens = set(doc_text.lower().split())
            overlap = len(q_tokens & d_tokens) / len(q_tokens) if q_tokens else 0.0
            score = round(0.7 * sim + 0.3 * overlap, 4)
            if score >= threshold:
                ranked.append(
                    {
                        "score": score,
                        "doc_id": meta.get("doc_id"),
                        "category": meta.get("category"),
                        "chunk_index": meta.get("chunk_index"),
                        "excerpt": doc_text,
                    }
                )

        ranked.sort(key=lambda r: r["score"], reverse=True)
        top = ranked[:top_k]
        if not top:
            return {
                "grounded": False,
                "reason": "No chunks met the relevance threshold; abstain rather than hallucinate.",
                "sources": [],
            }
        return {"grounded": True, "sources": top}
