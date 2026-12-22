"""Field-level accuracy on synthetic documents with real Docling.

    python -m tests.samples.evaluate --set dev|heldout|heldout2
"""
import argparse
import json
import re
import tempfile
import time
from collections import Counter
from pathlib import Path

from app.extraction.fields import extract
from app.extraction.sandbox import ExtractionError, Sandbox
from tests.samples import generate as g


def cases(name: str, root: Path):
    if name == "dev":
        for n, (layout, fn) in enumerate(g.DEV_LAYOUTS.items()):
            for i in range(3):
                d = g.record(n * 10 + i)
                yield f"{layout}-{i}", g.render(root / f"{layout}-{i}.pdf", fn, d), d
        for i in range(2):
            d = g.record(50 + i)
            src = g.render(root / f"src{i}.pdf", g.classic, d)
            yield f"scan-{i}", g.scan(src, root / f"scan-{i}.png"), d
        path, truth = g.receipt(root / "receipt.pdf")
        yield "receipt", path, truth
        path, truth = g.purchase_order(root / "po.pdf", g.record(60))
        yield "purchase_order", path, truth
    else:
        import importlib

        yield from importlib.import_module(f"tests.samples.{name}").cases(root)


def norm(v):
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="dev", dest="name")
    ap.add_argument("--out")
    args = ap.parse_args()
    box, right, total, wrong = Sandbox(), Counter(), Counter(), []
    retried = []
    with tempfile.TemporaryDirectory() as tmp:
        started = time.time()
        count = 0
        for label, path, truth in cases(args.name, Path(tmp)):
            count += 1
            try:
                ir = box.extract(str(path), 300, 2500, 1.4)
            except ExtractionError as exc:  # the worker also retries a crashed child once
                retried.append(f"{label}: {exc}")
                ir = box.extract(str(path), 300, 2500, 1.4)
            res = extract(ir)
            for field, expected in truth.items():
                if field == "line_items":
                    continue
                total[field] += 1
                got = res["fields"].get(field)
                if norm(got) == norm(expected):
                    right[field] += 1
                else:
                    wrong.append(f"{label}: {field} expected {expected!r} got {got!r}")
            expected_items = truth.get("line_items", [])
            for n, item in enumerate(expected_items):
                got = res["line_items"][n] if n < len(res["line_items"]) else {}
                for key, value in item.items():
                    total["line:" + key] += 1
                    if norm(got.get(key)) == norm(value):
                        right["line:" + key] += 1
                    else:
                        wrong.append(f"{label}: line {n + 1} {key} expected {value!r} got {got.get(key)!r}")
    box.close()
    header = [k for k in total if not k.startswith("line:")]
    lines = [k for k in total if k.startswith("line:")]

    def pct(keys):
        t = sum(total[k] for k in keys)
        return {"correct": sum(right[k] for k in keys), "total": t,
                "percent": round(100 * sum(right[k] for k in keys) / t, 1) if t else None}

    head_wrong = [w for w in wrong if ": line " not in w]
    missing = sum(w.endswith("got None") for w in head_wrong)
    report = {"header_missing_flagged_blank": missing, "header_wrong_value": len(head_wrong) - missing, "retried_after_crash": retried, "set": args.name, "documents": count, "seconds": round(time.time() - started, 1),
              "header_fields": pct(header), "line_item_cells": pct(lines),
              "per_field": {k: f"{right[k]}/{total[k]}" for k in total}, "errors": wrong}
    print(json.dumps(report, indent=2))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
