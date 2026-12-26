"""Reproducible synthetic routing + budget planning microbenchmark.

No API calls or database writes. Run from this folder with Python 3.10+.
"""
import argparse
from collections import Counter
import csv
import io
import json
from statistics import median
import sys
from time import perf_counter_ns

from evaluate import MINUTES, plan
from quality import MAX_ROWS, VERSION, parse, triage


# Deliberate cross-intent, duplicate, mismatch, unknown and negated examples.
# Each group has its own conversation suffix to avoid cloning one giant cluster.
TEMPLATES = [
    ("zh", "怎么还没有发货？", "product"),
    ("en", "Could you confirm the fabric and size?", "product"),
    ("es", "¿Cuánto tarda el envío?", "delivery"),
    ("zh", "不用退款，请告诉我进度", "refund"),
    ("en", "Can I exchange that size?", "product"),
    ("es", "¿Qué código de descuento tengo?", "promo"),
    ("zh", "下单还有优惠券吗？", "promo"),
    ("zh", "下单还有优惠券吗？", "product"),
    ("en", "Can you please resize the screen?", "other"),
    ("es", "No quiero una devolución.", "other"),
    ("zh", "这个快递单号能查 tracking 吗？", "delivery"),
    ("en", "How do I get a coupon, please?", "delivery"),
    ("es", "¿Me pueden ayudar con el seguimiento de mi paquete?", "delivery"),
    ("zh", "直播间什么时候开播？", "other"),
    ("en", "Refund please.", "refund"),
]


def workload(n):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["id", "lang", "text", "label"])
    for i in range(n):
        group, pos = divmod(i, len(TEMPLATES))
        lang, text, label = TEMPLATES[pos]
        writer.writerow([f"qa-{i:05}", lang, f"{text} #{group}", label])
    return buf.getvalue()


def run(n=MAX_ROWS, rounds=7, minutes=120):
    if not 1 <= n <= MAX_ROWS or not 1 <= rounds <= 100:
        raise ValueError("rows must be 1–2000 and rounds 1–100")
    raw = workload(n)
    snapshots = {}
    results = []
    for iteration in range(rounds + 1):
        t0 = perf_counter_ns()
        records = parse(raw)
        t1 = perf_counter_ns()
        rows = list(triage(records))
        t2 = perf_counter_ns()
        schedule = plan(rows, minutes)
        t3 = perf_counter_ns()
        # Validate outside the measured portion. Independently sum estimated costs.
        counts = Counter(r["reason"] for r in rows)
        costs = {r["id"]: MINUTES[r["reason"]] for r in rows if not r["final"]}
        if len(rows) != n:
            raise RuntimeError("record loss")
        for name in ("optimized", "fifo"):
            ids = schedule[name]
            if len(set(ids)) != len(ids) or sum(costs[key] for key in ids) > minutes:
                raise RuntimeError("invalid allocation")
        snapshot = dict(reasons=dict(counts), queue=len(costs), plans=schedule["stats"])
        if not iteration:
            snapshots = snapshot
            continue
        if snapshots != snapshot:
            raise RuntimeError("non-deterministic results")
        results.append((t1 - t0, t2 - t1, t3 - t2, t3 - t0))
    keys = ("csv", "triage", "plan", "total")
    medians = {k: round(median(values) / 1_000_000, 2)
               for k, values in zip(keys, zip(*results))}
    return dict(python=sys.version.split()[0], rules=VERSION, rows=n, rounds=rounds,
                csv_bytes=len(raw.encode("utf8")), budget_minutes=minutes,
                median_ms=medians, **snapshots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=MAX_ROWS)
    parser.add_argument("--rounds", type=int, default=7)
    parser.add_argument("--minutes", type=int, default=120)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.rows, args.rounds, args.minutes), indent=2))
    except ValueError as error:
        parser.error(str(error))
