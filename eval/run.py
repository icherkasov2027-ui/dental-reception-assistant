import argparse
import json
import statistics
import time
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from app.settings import Settings


def _get_nested(data: dict, dotted_path: str):
    current = data
    for part in dotted_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def _evaluate_expectation(body: dict, rule: dict) -> tuple[bool, str]:
    check = rule["check"]
    field = rule["field"]
    actual = _get_nested(body, field)

    if check == "equals":
        expected = rule["value"]
        ok = actual == expected
        return ok, f"{field}: expected {expected!r}, got {actual!r}"
    if check == "in_set":
        allowed = rule["values"]
        ok = actual in allowed
        return ok, f"{field}: expected one of {allowed!r}, got {actual!r}"
    if check == "non_empty":
        ok = bool(actual)
        return ok, f"{field}: expected non-empty, got {actual!r}"
    if check == "not_contains":
        forbidden = str(rule["value"]).lower()
        ok = forbidden not in str(actual or "").lower()
        return ok, f"{field}: forbidden {forbidden!r} in {actual!r}"
    return False, f"Unknown check: {check}"


def run_eval(k: int = 3, record: bool = False, delay_s: float = 6.0) -> dict:
    cases = json.loads(Path("eval/cases.json").read_text(encoding="utf-8"))
    eval_db = Path("data/eval_tmp.db")
    if eval_db.exists():
        eval_db.unlink()

    base = Settings()
    settings = Settings(
        llm_provider=base.llm_provider,
        llm_model=base.llm_model,
        llm_base_url=base.llm_base_url,
        llm_api_key=base.llm_api_key,
        db_path=str(eval_db),
        log_file="logs/eval.jsonl",
        record_responses=record,
    )
    client = TestClient(create_app(settings))

    latencies_ms: list[int] = []
    case_reports = []

    for case in cases:
        runs_passed = []
        run_details = []
        for run_idx in range(1, k + 1):
            if latencies_ms and delay_s > 0:
                time.sleep(delay_s)

            t0 = time.perf_counter()
            res = client.post("/api/triage", json=case["input"])
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            latencies_ms.append(elapsed_ms)

            if res.status_code != 200:
                runs_passed.append(False)
                run_details.append({"run": run_idx, "passed": False, "status": res.status_code})
                continue

            body = res.json()
            failures = []
            for rule in case["expect"]:
                ok, reason = _evaluate_expectation(body, rule)
                if not ok:
                    failures.append(reason)

            passed = len(failures) == 0
            runs_passed.append(passed)
            run_details.append(
                {
                    "run": run_idx,
                    "passed": passed,
                    "latency_ms": elapsed_ms,
                    "service_code": body["triage"]["service_code"],
                    "urgency": body["triage"]["urgency"],
                    "failures": failures,
                }
            )

        case_reports.append(
            {
                "id": case["id"],
                "kind": case["kind"],
                "pass_at_1": runs_passed[0],
                "pass_all_k": all(runs_passed),
                "runs": run_details,
            }
        )

    total = len(case_reports)
    pass_1_rate = round(sum(1 for c in case_reports if c["pass_at_1"]) / total * 100, 1)
    pass_k_rate = round(sum(1 for c in case_reports if c["pass_all_k"]) / total * 100, 1)
    sorted_lat = sorted(latencies_ms)
    p50 = int(statistics.median(sorted_lat)) if sorted_lat else 0
    p95_idx = max(0, int(len(sorted_lat) * 0.95) - 1)
    p95 = sorted_lat[p95_idx] if sorted_lat else 0

    summary = {
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "k": k,
        "total_cases": total,
        "pass_at_1_pct": pass_1_rate,
        "pass_all_k_pct": pass_k_rate,
        "latency_p50_ms": p50,
        "latency_p95_ms": p95,
        "cases": case_reports,
    }

    out_path = Path("eval/runs/pr15_run.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Model: {settings.llm_model} ({settings.llm_provider}) | k={k}")
    print(f"pass@1: {pass_1_rate}% | pass^{k}: {pass_k_rate}% | p50: {p50} ms | p95: {p95} ms")
    for c in case_reports:
        mark = "PASS" if c["pass_all_k"] else "FAIL"
        print(f"  [{mark}] {c['id']} ({c['kind']}) -> {c['runs'][0]}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=6.0)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--delay", type=float, default=6.0)
    args = parser.parse_args()
    run_eval(k=args.k, record=args.record, delay_s=args.delay)