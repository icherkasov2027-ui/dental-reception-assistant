import json
import statistics
import time
from pathlib import Path
from app.rag import ClinicKnowledgeBase


def evaluate_rag(top_k: int = 3) -> dict:
    kb = ClinicKnowledgeBase("kb")
    cases = json.loads(Path("eval/rag_cases.json").read_text(encoding="utf-8"))

    hits = 0
    reciprocal_ranks: list[float] = []
    latencies_us: list[int] = []
    details = []

    for case in cases:
        t0 = time.perf_counter()
        results = kb.search(case["query"], top_k=top_k)
        elapsed_us = int((time.perf_counter() - t0) * 1_000_000)
        latencies_us.append(elapsed_us)

        found_ids = [item.doc_id for item in results]
        expected = case["expected_doc_id"]
        hit = expected in found_ids
        if hit:
            hits += 1
            rank = found_ids.index(expected) + 1
            reciprocal_ranks.append(1.0 / rank)
        else:
            reciprocal_ranks.append(0.0)

        details.append(
            {
                "id": case["id"],
                "expected": expected,
                "retrieved": found_ids,
                "hit": hit,
                "latency_us": elapsed_us,
            }
        )

    total = len(cases)
    hit_rate = round(hits / total * 100, 1) if total else 0.0
    mrr = round(sum(reciprocal_ranks) / total, 3) if total else 0.0
    p50_us = int(statistics.median(latencies_us)) if latencies_us else 0

    summary = {
        "kb_chunks": len(kb.chunks),
        "total_queries": total,
        "top_k": top_k,
        "hit_at_3_pct": hit_rate,
        "mrr": mrr,
        "latency_p50_us": p50_us,
        "cases": details,
    }

    out_path = Path("eval/runs/pr16_rag_run.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"KB chunks: {len(kb.chunks)} | Queries: {total} | top_k={top_k}")
    print(f"hit@{top_k}: {hit_rate}% ({hits}/{total}) | MRR: {mrr} | p50 latency: {p50_us} µs")
    for item in details:
        mark = "HIT " if item["hit"] else "MISS"
        print(f"  [{mark}] {item['id']}: expected={item['expected']} -> got={item['retrieved']}")
    return summary


if __name__ == "__main__":
    evaluate_rag(top_k=3)