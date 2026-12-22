"""Writes the 10 invoices used by frontend/e2e/workflow.spec.ts, plus their ground truth.

    python -m tests.samples.workflow_fixtures OUT_DIR [--scans]

--scans turns two of them into PNG scans. OCR needs about 1.3 GB on top of the API, database and
worker, so use it only on a host with 4 GB of RAM or more.
"""
import json
import sys
from pathlib import Path

from tests.samples import layouts40

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    docs = []
    for i in range(10):
        path = out / f"invoice-{i:02d}.pdf"
        truth = layouts40.invoice(path, i)
        if "--scans" in sys.argv and i in (6, 7):
            path = layouts40.g.scan(path, out / f"invoice-{i:02d}.png")
        docs.append({"file": path.name, "truth": truth})
    (out / "truth.json").write_text(json.dumps(docs))
