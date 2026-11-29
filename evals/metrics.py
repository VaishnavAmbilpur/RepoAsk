"""
Deterministic evaluation metrics for RepoAsk Tier A and Tier B.

WHAT: Computes recall@k, MRR, citation validity, route accuracy, and abstain precision/recall.
WHY: Objective measurement of retrieval and routing quality with zero LLM cost.
ALTERNATIVE REJECTED: Relying solely on LLM-as-judge — expensive and non-deterministic.
FAILS WHEN: Input predictions are malformed.
"""

from pathlib import Path


def recall_at_k(retrieved_paths: list[str], expected_files: list[str], k: int = 5) -> float:
    if not expected_files:
        return 1.0
    top_k = set(retrieved_paths[:k])
    hits = sum(1 for ef in expected_files if ef in top_k)
    return hits / len(expected_files)


def mrr(retrieved_paths: list[str], expected_files: list[str]) -> float:
    if not expected_files:
        return 1.0
    exp_set = set(expected_files)
    for idx, p in enumerate(retrieved_paths, 1):
        if p in exp_set:
            return 1.0 / idx
    return 0.0


def citation_validity(citations: list[dict], repo_dir: Path) -> float:
    if not citations:
        return 1.0
    valid = 0
    for c in citations:
        fpath = repo_dir / c["path"]
        if not fpath.is_file():
            continue
        lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
        s = int(c.get("start_line", 1))
        e = int(c.get("end_line", s))
        if 1 <= s <= e <= len(lines) + 20:
            valid += 1
    return valid / len(citations)


def route_accuracy(preds: list[str], expected: list[str]) -> float:
    if not expected:
        return 1.0
    correct = sum(1 for p, e in zip(preds, expected) if p == e)
    return correct / len(expected)


def abstain_precision_recall(pred_abstain: list[bool], actual_unanswerable: list[bool]) -> tuple[float, float]:
    tp = sum(1 for p, a in zip(pred_abstain, actual_unanswerable) if p and a)
    fp = sum(1 for p, a in zip(pred_abstain, actual_unanswerable) if p and not a)
    fn = sum(1 for p, a in zip(pred_abstain, actual_unanswerable) if not p and a)
    prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    return prec, rec

