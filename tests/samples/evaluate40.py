"""Accuracy over the 40-layout set with real Docling.

    python -m tests.samples.evaluate40 [--half tune|holdout] [--out FILE] [--errors] [--cache DIR]
--errors prints individual mistakes for the tuning half only. --cache reuses Docling output so that
rule changes can be re-scored quickly; omit it for timing and failure-rate figures.
"""
import argparse
import json
import tempfile
import time
from collections import Counter
from pathlib import Path

from app.extraction.fields import extract
from app.extraction.sandbox import Sandbox
from tests.samples import layouts40
from tests.samples.evaluate import norm

NUMERIC = {"subtotal", "tax", "total", "quantity", "unit_price", "line_total"}


def ratio(c, name):
    good, total = c[name + "_ok"], c[name + "_n"]
    return {"correct": good, "total": total, "percent": round(100 * good / total, 1) if total else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--half", choices=["tune", "holdout"])
    ap.add_argument("--out")
    ap.add_argument("--errors", action="store_true")
    ap.add_argument("--cache")
    args = ap.parse_args()
    box = Sandbox()
    stats = {"tune": Counter(), "holdout": Counter()}
    errors, failures, started = [], [], time.time()

    def score(c, name, ok):
        c[name + "_n"] += 1
        c[name + "_ok"] += bool(ok)

    with tempfile.TemporaryDirectory() as tmp:
        for split, kind, label, path, truth in layouts40.cases(Path(tmp), args.half):
            c = stats[split]
            c["documents"] += 1
            cached = Path(args.cache) / f"{label}.json" if args.cache else None
            try:
                if cached and cached.exists():
                    ir = json.loads(cached.read_text())
                else:
                    ir = box.extract(str(path), 300, 2500, 1.4)
                    ir.pop("previews", None)
                    if cached:
                        cached.parent.mkdir(parents=True, exist_ok=True)
                        cached.write_text(json.dumps(ir))
                res = extract(ir)
                score(c, "processing", True)
            except Exception as exc:  # a failed document scores zero on every field
                failures.append(f"{label}: {type(exc).__name__}: {exc}")
                score(c, "processing", False)
                res = {"doc_type": None, "fields": {}, "line_items": []}
            score(c, "classification", res["doc_type"] == kind)
            wrong = []
            if res["doc_type"] != kind:
                wrong.append(f"classified {res['doc_type']}")
            for field, want in truth.items():
                if field == "line_items":
                    continue
                got = res["fields"].get(field)
                if want is None:
                    score(c, "absent_left_blank", got is None)
                    ok = got is None
                else:
                    ok = norm(got) == norm(want)
                    score(c, "header", ok)
                    score(c, "header_" + kind, ok)
                    if field in NUMERIC:
                        score(c, "numeric", ok)
                    if not ok:
                        c["header_blank" if got is None else "header_wrong"] += 1
                if not ok:
                    wrong.append(f"{field} expected {want!r} got {got!r}")
            bad_cells = 0
            for n, item in enumerate(truth["line_items"]):
                got = res["line_items"][n] if n < len(res["line_items"]) else {}
                for key, want in item.items():
                    ok = norm(got.get(key)) == norm(want)
                    score(c, "line_cells", ok)
                    if key in NUMERIC:
                        score(c, "numeric", ok)
                    bad_cells += not ok
            extra = len(res["line_items"]) - len(truth["line_items"])
            score(c, "item_count", extra == 0)
            if bad_cells or extra:
                wrong.append(f"line items: {bad_cells} bad cells, row count off by {extra}")
            if split == "tune" and args.errors and wrong:
                errors.append(f"{label}{path.suffix}: " + "; ".join(wrong))
    box.close()
    report = {"seconds": round(time.time() - started, 1), "cached_docling_output": bool(args.cache)}
    for split, c in stats.items():
        if not c["documents"]:
            continue
        report[split] = {"documents": c["documents"], **{n: ratio(c, n) for n in (
            "header", "header_invoice", "header_receipt", "header_purchase_order", "line_cells", "item_count",
            "numeric", "absent_left_blank", "classification", "processing")},
            "header_misses_left_blank": c["header_blank"], "header_misses_wrong_value": c["header_wrong"]}
    report["processing_failures"] = failures
    print(json.dumps(report, indent=1))
    for line in errors:
        print(line)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
