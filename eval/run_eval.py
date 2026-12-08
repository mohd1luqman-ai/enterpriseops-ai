import tempfile
import time
from app.rag import HybridKnowledgeBase

BENCHMARK_SET = [
    ("High priority lead SLA response time", "sop-leads", True),
    ("Viewing booking approval policy", "sop-leads", True),
    ("Quantum teleportation warranty terms", "sop-leads", False),
]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        kb = HybridKnowledgeBase(chroma_path=tmpdir, collection_name="eval_kb")
        kb.upsert_document(
            "sop-leads",
            "High priority leads require follow-up within 15 minutes. External emails and viewing bookings require manager approval before execution.",
            category="sop",
        )

        hits = 0
        latencies_ms: list[float] = []
        for query, expected_doc, should_ground in BENCHMARK_SET:
            t0 = time.perf_counter()
            res = kb.hybrid_search(query=query, top_k=2, threshold=0.2)
            latencies_ms.append((time.perf_counter() - t0) * 1000)

            if should_ground:
                matched = any(s["doc_id"] == expected_doc for s in res["sources"])
                if res["grounded"] and matched:
                    hits += 1
            else:
                if not res["grounded"]:
                    hits += 1

        recall_at_k = hits / len(BENCHMARK_SET)
        avg_latency = sum(latencies_ms) / len(latencies_ms)
        print(f"Benchmark Accuracy: {recall_at_k:.1%} ({hits}/{len(BENCHMARK_SET)}) | Avg Latency: {avg_latency:.2f} ms")


if __name__ == "__main__":
    main()
