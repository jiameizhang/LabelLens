"""Constrained QA scheduling and synthetic replay. Planner never sees gold labels."""
from collections import Counter
import csv
import json
from pathlib import Path
from quality import VERSION, _legacy, triage

# Relative review priorities, not calibrated error probabilities.
WEIGHTS = dict(conflict=8, mismatch=9, ambiguous=6, unknown=3, audit=1, negation=7)
MINUTES = {k: 2 if k in ("ambiguous", "unknown") else 1 for k in WEIGHTS}
REOPENED_WEIGHT = 10


def plan(rows, minutes):
    """Exact 0/1 knapsack, one vote per record. IDs preserve input order."""
    if type(minutes) is not int or not 0 <= minutes <= 120:
        raise ValueError("预算需在 0–120 分钟")
    jobs = []
    for row in rows:
        if row.get("escalated"):
            continue
        reason = row["reason"]
        if row.get("reopened"):
            # Reopened auto-passes require manual inspection, even if the
            # previous review's decision and timestamp remain in the snapshot.
            jobs.append((row["id"], MINUTES.get(reason, 1), REOPENED_WEIGHT))
        elif reason in WEIGHTS and not row.get("final") and not row.get("reviewed_at"):
            jobs.append((row["id"], MINUTES[reason], WEIGHTS[reason]))
    dp = [(0, ())] * (minutes + 1)
    fifo, left = [], minutes
    for key, cost, weight in jobs:
        if cost <= left:
            fifo.append(key)
            left -= cost
        else:
            # Strict FIFO stops at the first job it can't complete.
            left = 0
        for b in range(minutes, cost - 1, -1):
            score, ids = dp[b - cost]
            if score + weight > dp[b][0]:
                dp[b] = score + weight, ids + (key,)

    def stats(ids):
        selected = set(ids)
        return dict(minutes=sum(cost for k, cost, _ in jobs if k in selected),
                    score=sum(w for k, _, w in jobs if k in selected),
                    count=len(selected))

    selected = dict(optimized=list(dp[-1][1]), fifo=fifo)
    return dict(**selected, stats={k: stats(v) for k, v in selected.items()})


def replay(minutes=10, guard=True, *, version=None):
    """Compare frozen v1.0/v1.1 with current rules, on the same development data."""
    version = version or (VERSION if guard else "rules-1.0")
    if version not in ("rules-1.0", "rules-1.1", VERSION):
        raise ValueError("不支持的规则版本")
    with Path(__file__).with_name("challenge.csv").open(encoding="utf8") as f:
        data = list(csv.DictReader(f))
    gold = {x["id"]: x.pop("gold") for x in data}
    rows = list(triage(data) if version == VERSION
                else _legacy(data, sample=10, guard=version == "rules-1.1"))
    selected = plan(rows, minutes)
    wrong = {x["id"] for x in rows if gold[x["id"]] != x["label"]}
    summary = {}
    for lang in ["all", "zh", "en", "es"]:
        subset = [x for x in rows if lang == "all" or x["lang"] == lang]
        passed = [x["id"] for x in subset if x["reason"] == "pass"]
        missed = wrong.intersection(passed)
        summary[lang] = dict(total=len(subset), queue=len(subset)-len(passed),
                             auto=len(passed), missed=sorted(missed),
                             error_rate=len(missed)/len(passed) if passed else None)
    confusion = Counter(f'{gold[x["id"]]} → {x["suggestion"] or "abstain"}' for x in rows)
    strategies = {}
    for name in ("optimized", "fifo"):
        ids = selected[name]
        strategies[name] = dict(ids=ids, captured=len(wrong.intersection(ids)),
                                **selected["stats"][name])
    return dict(minutes=minutes, version=version, errors=len(wrong), summary=summary,
                confusion=confusion, strategies=strategies)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Replay the synthetic regression fixture")
    parser.add_argument("minutes", nargs="?", type=int, choices=range(121),
                        default=10, metavar="0–120")
    m = parser.parse_args().minutes
    print(json.dumps({"baseline": replay(m, False),
                      "guarded": replay(m, version="rules-1.1"),
                      "current": replay(m)}, indent=2, ensure_ascii=False))
