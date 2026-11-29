"""
Tier A offline evaluation: retrieval, routing, and abstention with ZERO LLM calls.

WHAT: Runs retrieval and routing on golden.jsonl against indexed local fixtures.
WHY: Fast, free, deterministic regression gate for CI and retrieval ablations.
ALTERNATIVE REJECTED: Calling LLMs in CI — slow, non-deterministic, burns free quota.
FAILS WHEN: Any metric falls below evals/thresholds.json.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.ask import classify_query_intent, search_code  # noqa: E402
from evals.loader import index_fixtures  # noqa: E402
from evals.metrics import abstain_precision_recall, mrr, recall_at_k, route_accuracy  # noqa: E402

GOLDEN = ROOT / "evals" / "datasets" / "golden.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"
THRESHOLDS = ROOT / "evals" / "thresholds.json"


def main() -> int:
    rows = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]
    abstain_threshold = float(os.getenv("ABSTAIN_THRESHOLD", "0.50"))

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "eval_tier_a.db"
        repo_ids = index_fixtures(db_path)

        recalls: list[float] = []
        mrrs: list[float] = []
        pred_routes: list[str] = []
        exp_routes: list[str] = []
        pred_abstain: list[bool] = []
        actual_unanswerable: list[bool] = []
        ans_scores: list[float] = []
        unans_scores: list[float] = []

        for row in rows:
            repo_id = repo_ids[row["repo"]]
            q = row["question"]
            intent = classify_query_intent(q)
            pred_routes.append(intent["track"])
            exp_routes.append(row["expected_route"])

            chunks = search_code(repo_id, q, top_k=10)
            top_score = chunks[0]["score"] if chunks else 0.0
            is_abstained = (not chunks) or (abstain_threshold > 0 and top_score < abstain_threshold)

            pred_abstain.append(is_abstained)
            actual_unanswerable.append(not row["answerable"])

            if row["answerable"]:
                ans_scores.append(top_score)
                paths = [c["path"] for c in chunks]
                recalls.append(recall_at_k(paths, row["expected_files"], k=5))
                mrrs.append(mrr(paths, row["expected_files"]))
            else:
                unans_scores.append(top_score)

    avg_recall5 = round(sum(recalls) / len(recalls), 4) if recalls else 0.0
    avg_mrr = round(sum(mrrs) / len(mrrs), 4) if mrrs else 0.0
    r_acc = round(route_accuracy(pred_routes, exp_routes), 4)
    ab_prec, ab_rec = abstain_precision_recall(pred_abstain, actual_unanswerable)

    summary = {
        "recall_at_5": avg_recall5,
        "mrr": avg_mrr,
        "route_accuracy": r_acc,
        "abstain_precision": round(ab_prec, 4),
        "abstain_recall": round(ab_rec, 4),
        "rows_evaluated": len(rows),
        "answerable_top_scores": {
            "min": round(min(ans_scores), 4) if ans_scores else 0.0,
            "max": round(max(ans_scores), 4) if ans_scores else 0.0,
            "mean": round(sum(ans_scores) / len(ans_scores), 4) if ans_scores else 0.0,
        },
        "unanswerable_top_scores": {
            "min": round(min(unans_scores), 4) if unans_scores else 0.0,
            "max": round(max(unans_scores), 4) if unans_scores else 0.0,
            "mean": round(sum(unans_scores) / len(unans_scores), 4) if unans_scores else 0.0,
        },
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "tier_a.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Tier A Results ({len(rows)} rows):")
    print(f"  recall@5:          {summary['recall_at_5']:.4f}")
    print(f"  MRR:               {summary['mrr']:.4f}")
    print(f"  route_accuracy:    {summary['route_accuracy']:.4f}")
    print(f"  abstain_precision: {summary['abstain_precision']:.4f}")
    print(f"  abstain_recall:    {summary['abstain_recall']:.4f}")
    print(f"  answerable scores:   {summary['answerable_top_scores']}")
    print(f"  unanswerable scores: {summary['unanswerable_top_scores']}")

    if THRESHOLDS.exists():
        thresh = json.loads(THRESHOLDS.read_text(encoding="utf-8"))
        failed = []
        for k, min_val in thresh.items():
            if summary.get(k, 0.0) < min_val:
                failed.append(f"{k}: {summary.get(k, 0.0):.4f} < {min_val:.4f}")
        if failed:
            print("[FAIL] Below thresholds:", ", ".join(failed))
            return 1
        print("[PASS] All Tier A metrics meet thresholds")
    return 0


if __name__ == "__main__":
    sys.exit(main())

