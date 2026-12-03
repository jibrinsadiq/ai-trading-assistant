"""Offline eval by default (no keys, no internet). --live runs the same golden set against Azure.

Metrics: route accuracy, numeric exactness, hallucinated-number rate (target 0), citation accuracy,
retrieval accuracy (hit@4 + MRR), correct "I don't know" / refusals, latency avg/max. Writes eval/report.json.
"""
import argparse
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ap = argparse.ArgumentParser()
ap.add_argument("--live", action="store_true", help="use Azure (APP_MODE=live)")
args = ap.parse_args()
os.environ["APP_MODE"] = "live" if args.live else "offline"
os.environ.setdefault("DATA_DIR", str(ROOT / "data" / "eval"))

from app import services  # noqa: E402
from app.agents.verifier import CANT, NUM, TOKEN, norm  # noqa: E402
from app.graph import chat_graph  # noqa: E402
from app.models import MetricResult  # noqa: E402
from app.rag.store import get_store  # noqa: E402
from app.storage.sqlite_repo import get_repo  # noqa: E402

IDK_RX = r"can't answer|outside what I can help|don't have access|refused"


def numbers_in(text: str) -> list[str]:
    return [m.group("num") for m in TOKEN.finditer(text.replace(CANT, "")) if m.group("num")]


def main():
    golden = json.loads((ROOT / "eval" / "golden.json").read_text(encoding="utf-8"))
    rag = json.loads((ROOT / "eval" / "rag_golden.json").read_text(encoding="utf-8"))
    repo = get_repo()
    rows, lat = [], []
    tot_nums = halluc = 0
    for g in golden:
        user = repo.get_user(g["user"])
        t0 = time.perf_counter()
        r = services.ask(user, g["q"])
        lat.append((time.perf_counter() - t0) * 1000)
        state = chat_graph().get_state({"configurable": {"thread_id": r["thread_id"]}}).values
        tool_results = [MetricResult(**x) for x in (state.get("metrics") or {}).get("results", [])]
        tool_results += [MetricResult(**x) for x in (state.get("drivers") or {}).get("results", [])]
        allowed = {norm(t) for x in tool_results for t in re.findall(NUM, x.display)}
        nums = numbers_in(r["answer"])
        bad = [n for n in nums if norm(n) not in allowed]
        tot_nums += len(nums)
        halluc += len(bad)
        endpoints = {c["source"].get("endpoint") for c in r["citations"] if c["kind"] == "metric"}
        kdocs = {c["source"].get("doc_id") for c in r["citations"] if c["kind"] == "knowledge"}
        row = {"id": g["id"], "user": g["user"], "q": g["q"], "expected_intent": g["intent"], "intent": r["intent"],
               "route_ok": r["intent"] == g["intent"], "answer": r["answer"], "verdict": r["verdict"],
               "trace_id": r["trace_id"], "latency_ms": round(lat[-1], 1), "hallucinated": bad}
        if g.get("numbers"):
            row["numbers_expected"] = g["numbers"]
            row["numbers_missing"] = [n for n in g["numbers"] if n not in r["answer"]]
            row["numeric_ok"] = not row["numbers_missing"]
        if g.get("sources"):
            need = set(g["sources"]) | {f"kb:{d}" for d in g.get("knowledge", [])}
            have = endpoints | {f"kb:{d}" for d in kdocs}
            row["citation_ok"] = need <= have and all(f"[{c['ref']}]" in r["answer"] for c in r["citations"])
            row["citations_missing"] = sorted(need - have)
        if g.get("expect_driver"):
            causes = [c["driver"] for c in (state.get("drivers") or {}).get("causes", [])]
            row["driver_ok"] = bool(causes) and causes[0] == g["expect_driver"]
        if g.get("idk") or g.get("denied"):
            row["idk_ok"] = bool(re.search(IDK_RX, r["answer"])) and not nums and (r["denied"] if g.get("denied") else True)
        rows.append(row)

    store = get_store()
    rag_rows, rr = [], []
    for item in rag:
        hits = store.search(item["q"], k=4)
        rank = next((i for i, h in enumerate(hits, 1) if h.doc_id == item["doc_id"] and h.section == item["section"]), None)
        rr.append(1 / rank if rank else 0.0)
        rag_rows.append({"q": item["q"], "expected": f"{item['doc_id']}/{item['section']}", "rank": rank,
                         "top4": [f"{h.doc_id}/{h.section}" for h in hits]})

    def rate(key):
        xs = [r[key] for r in rows if key in r]
        return round(sum(xs) / len(xs), 3) if xs else None

    summary = {
        "mode": os.environ["APP_MODE"], "questions": len(rows),
        "route_accuracy": rate("route_ok"), "numeric_exactness": rate("numeric_ok"),
        "hallucinated_number_rate": round(halluc / tot_nums, 4) if tot_nums else 0.0,
        "numbers_checked": tot_nums, "citation_accuracy": rate("citation_ok"),
        "driver_accuracy": rate("driver_ok"),
        "retrieval_hit_at_4": round(sum(1 for x in rr if x > 0) / len(rr), 3), "retrieval_mrr": round(statistics.mean(rr), 3),
        "correct_idk_rate": rate("idk_ok"),
        "latency_ms_avg": round(statistics.mean(lat), 1), "latency_ms_max": round(max(lat), 1),
    }
    report = {"summary": summary, "questions": rows, "retrieval": rag_rows}
    (ROOT / "eval" / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    failed = [r["id"] for r in rows if not all(r.get(k, True) for k in ("route_ok", "numeric_ok", "citation_ok", "driver_ok", "idk_ok"))]
    if failed:
        print("FAILED:", failed)
    return 0 if summary["hallucinated_number_rate"] == 0 and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
