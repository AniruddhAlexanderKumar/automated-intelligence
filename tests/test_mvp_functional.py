"""The primary MVP scenario, end to end, with real Docling extraction and real PostgreSQL.

Only Razorpay's HTTP API is stubbed (no merchant test keys in CI); signature verification is real.
"""
import hashlib
import hmac
import io
import json
from decimal import Decimal

import openpyxl
import pytest

from app import billing
from app.extraction.sandbox import Sandbox
from tests.conftest import drain
from tests.samples import generate as g

pytestmark = pytest.mark.docling


def test_mvp_workflow(account, tmp_path, monkeypatch):
    # 1-2: register, create organisation
    acme = account("owner@acme.example")
    acme.set_plan("starter")

    # 3: upload 10 invoices; one has a wrong total and one lacks an invoice date
    truths, uploads = {}, []
    layouts = list(g.DEV_LAYOUTS.values())
    for i in range(10):
        truth = g.record(200 + i)
        printed = dict(truth)
        if i == 3:
            printed["total"] = f"{Decimal(truth['total']) + 500:.2f}"
        if i == 6:
            printed["invoice_date"] = None
        layout = g.classic if i in (3, 6) else layouts[i % 3]
        name = f"invoice-{i}.pdf"
        uploads.append((name, g.render(tmp_path / name, layout, printed).read_bytes()))
        truths[name] = truth
    response = acme.upload(*uploads)
    assert response.status_code == 201 and len(response.json()["documents"]) == 10
    listed = acme.get(acme.url("/documents")).json()["items"]
    assert {d["status"] for d in listed} == {"queued"}  # 4: asynchronous

    sandbox = Sandbox()
    try:
        drain(sandbox)
    finally:
        sandbox.close()
    docs = {d["filename"]: acme.get(acme.url(f"/documents/{d['id']}")).json()
            for d in acme.get(acme.url("/documents")).json()["items"]}
    assert {d["status"] for d in docs.values()} == {"needs_review"}

    # 5: metadata and line items
    for name, truth in truths.items():
        assert docs[name]["doc_type"] == "invoice"
        assert docs[name]["fields"]["invoice_number"] == truth["invoice_number"]
        assert len(docs[name]["line_items"]) == len(truth["line_items"])
        assert docs[name]["previews"] == 1

    # 6: flags
    assert "total_arithmetic" in {i["code"] for i in docs["invoice-3.pdf"]["issues"]}
    assert any(i["code"] == "missing_field" and i["field"] == "invoice_date" for i in docs["invoice-6.pdf"]["issues"])
    blocked = acme.post(acme.url(f"/documents/{docs['invoice-3.pdf']['id']}/approve"),
                        json={"version": docs["invoice-3.pdf"]["version"]})
    assert blocked.status_code == 409

    # 7: review and correct
    for name, key in (("invoice-3.pdf", "total"), ("invoice-6.pdf", "invoice_date")):
        d = docs[name]
        r = acme.patch(acme.url(f"/documents/{d['id']}"),
                       json={"version": d["version"], "fields": {key: truths[name][key]}})
        assert r.status_code == 200, r.text
        assert r.json()["changes"][0]["field"] == key and not [i for i in r.json()["issues"] if i["severity"] == "error"]
        docs[name] = r.json()

    # 8: approve all
    for d in docs.values():
        r = acme.post(acme.url(f"/documents/{d['id']}/approve"), json={"version": d["version"]})
        assert r.status_code == 200, r.text

    # 9-10: export and verify the spreadsheet cell by cell
    ids = [d["id"] for d in docs.values()]
    made = acme.post(acme.url("/exports"), json={"document_ids": ids, "format": "xlsx"}).json()
    assert made["document_count"] == 10
    book = openpyxl.load_workbook(io.BytesIO(acme.client.get(made["url"]).content))
    header, *rows = [list(r) for r in book["Documents"].values]
    by_file = {r[header.index("filename")]: dict(zip(header, r, strict=True)) for r in rows}
    for name, truth in truths.items():
        row = by_file[name]
        for key in ("invoice_number", "invoice_date", "supplier_name", "currency"):
            assert row[key] == truth[key], (name, key)
        for key in ("subtotal", "tax", "total"):
            assert Decimal(str(row[key])) == Decimal(truth[key]), (name, key)
    assert book["Line items"].max_row - 1 == sum(len(t["line_items"]) for t in truths.values())

    # 11: search by supplier
    supplier = truths["invoice-0.pdf"]["supplier_name"]
    found = acme.get(acme.url("/documents"), params={"supplier": supplier.split()[0]}).json()
    assert found["total"] == sum(t["supplier_name"] == supplier for t in truths.values())
    assert acme.get(acme.url("/documents"), params={"q": truths["invoice-5.pdf"]["invoice_number"]}).json()["total"] == 1

    # 12: another organisation cannot reach anything
    rival = account("rival@other.example", "Rival Co")
    target = docs["invoice-0.pdf"]["id"]
    for path in (f"/documents/{target}", f"/documents/{target}/pages/0", f"/documents/{target}/original"):
        assert rival.get(acme.url(path)).status_code == 404  # via Acme's org id
        assert rival.get(rival.url(path)).status_code == 404  # via their own org id
    assert rival.post(rival.url("/exports"), json={"document_ids": [target], "format": "csv"}).status_code == 404
    assert rival.get(rival.url("/documents"), params={"q": supplier}).json()["total"] == 0

    # 13: quota (Free = 20 documents a month, one per upload)
    pdf = uploads[0][1]
    for n in range(20):
        assert rival.upload((f"{n}.pdf", pdf)).status_code == 201
    assert rival.upload(("21.pdf", pdf)).status_code == 402

    # 14: Razorpay test-mode subscription
    monkeypatch.setattr(billing, "_call", lambda method, path, **kw: {"id": "sub_TEST123", "status": "created"})
    made = rival.post(rival.url("/billing/checkout"), json={"plan": "starter"})
    assert made.json() == {"subscription_id": "sub_TEST123", "key_id": "rzp_test_dummy"}
    good = hmac.new(b"test_key_secret", b"pay_1|sub_TEST123", hashlib.sha256).hexdigest()
    body = {"razorpay_payment_id": "pay_1", "razorpay_subscription_id": "sub_TEST123", "razorpay_signature": "0" * 64}
    assert rival.post(rival.url("/billing/verify"), json=body).status_code == 400
    assert rival.post(rival.url("/billing/verify"), json={**body, "razorpay_signature": good}).json()["plan"] == "starter"
    assert rival.upload(("21.pdf", pdf)).status_code == 201  # entitlement applied

    event = json.dumps({"event": "subscription.cancelled",
                        "payload": {"subscription": {"entity": {"id": "sub_TEST123"}}}}).encode()
    signed = {"x-razorpay-signature": hmac.new(b"test_webhook_secret", event, hashlib.sha256).hexdigest(),
              "x-razorpay-event-id": "evt_1"}
    assert acme.client.post("/api/webhooks/razorpay", content=event, headers=signed).json()["result"] == "processed"
    assert acme.client.post("/api/webhooks/razorpay", content=event, headers=signed).json()["result"] == "duplicate"
    assert rival.upload(("22.pdf", pdf)).status_code == 402  # back on Free
