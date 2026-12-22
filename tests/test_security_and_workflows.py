import hashlib
import hmac
import io
import json
import logging
import re
import zipfile

import openpyxl
import pytest

from app import models as m
from app.config import Settings
from app.db import new_session
from app.files import clean_name
from app.security import sign
from tests.conftest import FakeSandbox, drain, invoice_pdf, make_pdf


def zipped(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_upload_validation_rejects_bad_files_but_keeps_good_ones(account):
    a = account()
    a.set_plan("starter")
    office = {"[Content_Types].xml": "<x/>", "word/document.xml": "<x/>"}
    r = a.upload(("good.pdf", invoice_pdf()), ("evil.pdf", b"MZ not a pdf"), ("run.exe", b"MZ"),
                 ("macro.docx", zipped({**office, "word/vbaProject.bin": "x"})),
                 ("bomb.docx", zipped({**office, "word/big.xml": "0" * 30_000_000})),
                 ("slip.docx", zipped({**office, "../../etc/passwd": "x"}))).json()
    assert [d["filename"] for d in r["documents"]] == ["good.pdf"]
    assert {x["filename"] for x in r["rejected"]} == {"evil.pdf", "run.exe", "macro.docx", "bomb.docx", "slip.docx"}
    assert clean_name("../../etc/passwd") == "passwd"
    assert clean_name("..\\..\\x.pdf") == "x.pdf"


def test_free_plan_has_no_bulk_upload(account):
    a = account()
    assert a.upload(("a.pdf", invoice_pdf()), ("b.pdf", invoice_pdf("INV-2"))).status_code == 402


def test_one_failed_document_does_not_fail_the_batch_then_retry_and_cancel(account):
    a = account()
    a.set_plan("starter")
    batch = a.upload(("ok.pdf", invoice_pdf()), ("bad.pdf", make_pdf("EXPLODE")), ("ok2.pdf", invoice_pdf("INV-2"))).json()
    drain()
    state = a.get(a.url("/batches")).json()[0]
    assert state["counts"] == {"needs_review": 2, "failed": 1}
    bad = next(d for d in state["documents"] if d["filename"] == "bad.pdf")
    assert "simulated parser crash" in bad["log"][-1]["message"]
    assert a.post(a.url(f"/documents/{bad['id']}/retry")).status_code == 200
    assert a.post(a.url(f"/batches/{batch['batch_id']}/cancel")).json() == {"cancelled": 1}
    drain()
    assert a.get(a.url(f"/documents/{bad['id']}")).json()["status"] == "cancelled"


def test_retryable_errors_back_off_and_stale_jobs_recover(account):
    from app.worker import recover_stale, run_once

    class Flaky(FakeSandbox):
        def extract(self, *args):
            raise OSError("disk hiccup")

    a = account()
    a.upload(("a.pdf", invoice_pdf()))
    assert run_once(Flaky())
    assert not run_once(Flaky())  # delayed by backoff
    with new_session() as db:
        job = db.query(m.Job).one()
        assert job.status == "queued" and job.attempts == 1
        job.status, job.locked_at = "running", m.now().replace(year=2000)
        db.commit()
        assert recover_stale(db) == 1
        assert db.query(m.Job).one().status == "queued"


def test_duplicates_are_flagged(account):
    a = account()
    a.set_plan("starter")
    a.upload(("one.pdf", invoice_pdf()))
    drain()
    a.upload(("copy.pdf", invoice_pdf()), ("same-number.pdf", invoice_pdf(total="119.00", subtotal="101.00")))
    drain()
    docs = a.get(a.url("/documents")).json()["items"]
    codes = {d["filename"]: {i["code"] for i in a.get(a.url(f"/documents/{d['id']}")).json()["issues"]} for d in docs}
    assert {"duplicate_file", "duplicate_invoice_number"} <= codes["copy.pdf"]
    assert "duplicate_invoice_number" in codes["same-number.pdf"]


def test_formula_injection_is_neutralised(account):
    a = account()
    a.upload(("a.pdf", invoice_pdf()))
    drain()
    doc = a.get(a.url("/documents")).json()["items"][0]
    d = a.get(a.url(f"/documents/{doc['id']}")).json()
    a.patch(a.url(f"/documents/{d['id']}"), json={"version": d["version"], "fields": {
        "supplier_name": '=HYPERLINK("http://evil","x")'}, "line_items": [{"description": "@SUM(A1)"}]})
    d = a.get(a.url(f"/documents/{d['id']}")).json()
    approval = {"version": d["version"], "override_reason": "test"}
    assert a.post(a.url(f"/documents/{d['id']}/approve"), json=approval).status_code == 200
    body = {"document_ids": [d["id"]]}
    url = a.post(a.url("/exports"), json={**body, "format": "xlsx"}).json()["url"]
    book = openpyxl.load_workbook(io.BytesIO(a.client.get(url).content))
    cells = [c for ws in book for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [c for c in cells if c.data_type == "f" or c.value.startswith(("=", "@"))]
    url = a.post(a.url("/exports"), json={**body, "format": "csv"}).json()["url"]
    assert "'=HYPERLINK" in a.client.get(url).text
    url = a.post(a.url("/exports"), json={**body, "format": "zip"}).json()["url"]
    names = zipfile.ZipFile(io.BytesIO(a.client.get(url).content)).namelist()
    assert {"data.xlsx", "documents.csv", "line_items.csv", "data.json"} <= set(names)


def test_download_links_expire_and_cannot_be_tampered(account):
    a = account()
    a.upload(("a.pdf", invoice_pdf()))
    drain()
    doc = a.get(a.url("/documents")).json()["items"][0]["id"]
    assert a.post(a.url("/exports"), json={"document_ids": [doc], "format": "csv"}).status_code == 422  # unapproved
    d = a.get(a.url(f"/documents/{doc}")).json()
    a.post(a.url(f"/documents/{doc}/approve"), json={"version": d["version"], "override_reason": "test"})
    made = a.post(a.url("/exports"), json={"document_ids": [doc], "format": "csv"}).json()
    assert a.client.get(made["url"]).status_code == 200
    assert a.client.get(made["url"][:-2] + "00").status_code == 403
    assert a.client.get(f"/api/downloads/{made['id']}?sig={sign(made['id'], -1)}").status_code == 403
    assert a.client.get(f"/api/downloads/{made['id']}").status_code == 403


def test_roles_invitations_seats_and_api_keys(account):
    owner = account()
    invite = {"email": "v@example.com", "role": "viewer"}
    assert owner.post(owner.url("/invitations"), json=invite).status_code == 402  # Free has one seat
    owner.set_plan("professional")
    link = owner.post(owner.url("/invitations"), json=invite).json()["link"]
    token = link.split("invite=")[1]
    wrong = account("wrong@example.com", None)
    assert wrong.post("/api/invitations/accept", json={"token": token}).status_code == 400
    viewer = account("v@example.com", None)
    assert viewer.post("/api/invitations/accept", json={"token": token}).status_code == 200
    viewer.org, viewer.workspace = owner.org, owner.workspace
    assert viewer.get(viewer.url("/documents")).status_code == 200
    assert viewer.upload(("a.pdf", invoice_pdf())).status_code == 403
    assert viewer.get(viewer.url("/audit")).status_code == 403

    key = owner.post(owner.url("/api-keys"), json={"name": "erp"}).json()["key"]
    api = {"x-api-key": key}
    assert owner.client.get(owner.url("/documents"), headers=api).status_code == 200
    other = account("x@example.com", "Other")
    assert owner.client.get(other.url("/documents"), headers=api).status_code == 404
    statuses = [owner.client.get(owner.url("/documents"), headers=api).status_code for _ in range(70)]
    assert 429 in statuses
    owner.set_plan("free")
    assert owner.client.get(owner.url("/documents"), headers=api).status_code == 403


def test_email_verification_and_password_reset(client, monkeypatch, caplog):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "require_email_verification", True)
    caplog.set_level(logging.WARNING, logger="automated")
    body = {"email": "new@example.com", "name": "New", "password": "a-long-password-1"}
    assert client.post("/api/auth/register", json=body).json() == {"verification_required": True}
    assert client.post("/api/auth/login", json=body).status_code == 403
    token = re.findall(r"verify=([\w-]+)", caplog.text)[-1]
    assert client.post("/api/auth/verify", json={"token": token}).status_code == 200
    session = client.post("/api/auth/login", json=body).json()["token"]
    client.post("/api/auth/forgot", json={"email": body["email"]})
    reset = re.findall(r"reset=([\w-]+)", caplog.text)[-1]
    assert client.post("/api/auth/reset", json={"token": reset, "password": "another-password-2"}).status_code == 200
    assert client.get("/api/me", headers={"Authorization": f"Bearer {session}"}).status_code == 401
    assert client.post("/api/auth/reset", json={"token": reset, "password": "another-password-3"}).status_code == 400


def test_login_is_rate_limited(client):
    body = {"email": "nobody@example.com", "password": "wrong-password"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_webhooks_reject_bad_signatures_and_never_revive_cancelled(account):
    a = account()
    with new_session() as db:
        db.add(m.Subscription(org_id=a.org, plan="starter", provider_id="sub_9", status="cancelled"))
        db.commit()
    body = json.dumps({"event": "subscription.charged", "payload": {"subscription": {"entity": {"id": "sub_9"}}}}).encode()
    assert a.client.post("/api/webhooks/razorpay", content=body, headers={"x-razorpay-signature": "no"}).status_code == 400
    sig = hmac.new(b"test_webhook_secret", body, hashlib.sha256).hexdigest()
    assert a.client.post("/api/webhooks/razorpay", content=body, headers={"x-razorpay-signature": sig}).json() == {"result": "stale"}


def test_live_razorpay_keys_and_weak_production_secrets_are_refused():
    with pytest.raises(RuntimeError):
        Settings(razorpay_key_id="rzp_live_abc").check()
    with pytest.raises(RuntimeError):
        Settings(environment="production", secret_key="short").check()


def test_retention_and_org_deletion_remove_stored_files(account):
    from app.storage import get_storage
    from app.worker import housekeeping

    a = account()
    a.upload(("a.pdf", invoice_pdf()))
    with new_session() as db:
        doc = db.query(m.Document).one()
        key = doc.storage_key
        doc.created_at = m.now().replace(year=2000)
        db.get(m.Organisation, a.org).settings = {"retention_days": 30}
        db.commit()
        housekeeping(db)
        assert db.query(m.Document).count() == 0
    root = get_storage().root
    assert not (root / key).exists()
    a.upload(("b.pdf", invoice_pdf()))
    assert a.client.delete(f"/api/orgs/{a.org}", headers=a.headers).status_code == 200
    assert not list((root / a.org).rglob("*.pdf"))


def test_s3_storage_backend(monkeypatch):
    import boto3
    from moto import mock_aws

    from app.config import get_settings
    from app.storage import get_storage

    s = get_settings()
    for key, value in {"storage_backend": "s3", "s3_bucket": "docs", "s3_region": "us-east-1",
                       "s3_access_key": "x", "s3_secret_key": "y"}.items():
        monkeypatch.setattr(s, key, value)
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="docs")
        store = get_storage()
        store.put("org/a.pdf", b"hello")
        assert store.get("org/a.pdf") == b"hello"
        store.delete("org/a.pdf")


def test_cancel_or_delete_during_processing_never_resurrects_the_job(account):
    from app.worker import claim, process

    a = account()
    a.set_plan("starter")
    batch = a.upload(("bad.pdf", make_pdf("EXPLODE")), ("ok.pdf", invoice_pdf())).json()

    class CancelThenFail(FakeSandbox):
        def extract(self, path, *args):
            a.post(a.url(f"/batches/{batch['batch_id']}/cancel"))
            raise OSError("failed after cancel")

    with new_session() as db:
        process(db, claim(db), CancelThenFail())
        assert {j.status for j in db.query(m.Job)} == {"cancelled"}
        assert {d.status for d in db.query(m.Document)} == {"cancelled"}
    a.upload(("x.pdf", invoice_pdf("INV-7")))

    class DeleteMidway(FakeSandbox):
        def extract(self, path, *args):
            result = super().extract(path)
            with new_session() as other:
                doc = other.query(m.Document).filter_by(filename="x.pdf").one()
            a.post(a.url("/documents/delete"), json={"document_ids": [doc.id]})
            return result

    with new_session() as db:
        process(db, claim(db), DeleteMidway())  # must not raise
        assert db.query(m.Document).filter_by(filename="x.pdf").count() == 0


def test_late_webhook_does_not_downgrade_a_newer_subscription(account):
    a = account()
    a.set_plan("professional")
    with new_session() as db:
        db.add(m.Subscription(org_id=a.org, plan="starter", provider_id="sub_old", status="active"))
        db.add(m.Subscription(org_id=a.org, plan="professional", provider_id="sub_new", status="active"))
        db.commit()
    body = json.dumps({"event": "subscription.cancelled", "payload": {"subscription": {"entity": {"id": "sub_old"}}}}).encode()
    sig = hmac.new(b"test_webhook_secret", body, hashlib.sha256).hexdigest()
    a.client.post("/api/webhooks/razorpay", content=body, headers={"x-razorpay-signature": sig})
    with new_session() as db:
        assert db.get(m.Organisation, a.org).plan == "professional"


def test_downgrade_makes_extra_members_read_only(account):
    owner = account()
    owner.set_plan("starter")
    link = owner.post(owner.url("/invitations"), json={"email": "e@example.com", "role": "editor"}).json()["link"]
    editor = account("e@example.com", None)
    editor.post("/api/invitations/accept", json={"token": link.split("invite=")[1]})
    editor.org, editor.workspace = owner.org, owner.workspace
    assert editor.upload(("a.pdf", invoice_pdf())).status_code == 201
    owner.set_plan("free")
    assert editor.upload(("b.pdf", invoice_pdf("INV-2"))).status_code == 402
    assert editor.get(editor.url("/documents")).status_code == 200
    assert owner.upload(("c.pdf", invoice_pdf("INV-3"))).status_code == 201


def test_account_update_and_login_audit(account, client):
    a = account()
    other = client.post("/api/auth/login", json={"email": "owner@example.com", "password": "correct-horse-battery"}).json()["token"]
    body = {"current_password": "wrong-password-here", "new_password": "brand-new-password-9"}
    assert a.client.patch("/api/auth/account", headers=a.headers, json=body).status_code == 400
    body["current_password"] = "correct-horse-battery"
    assert a.client.patch("/api/auth/account", headers=a.headers, json={**body, "name": "Asha"}).status_code == 200
    assert a.get("/api/me").json()["name"] == "Asha"
    assert client.get("/api/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    client.post("/api/auth/login", json={"email": "owner@example.com", "password": "brand-new-password-9"})
    assert "auth.login" in {row["action"] for row in a.get(a.url("/audit")).json()}


def test_chunked_upload_without_content_length_is_capped(account, monkeypatch):
    from app.main import BodyLimit, app

    a = account()
    layer = app.middleware_stack
    while not isinstance(layer, BodyLimit):
        layer = layer.app
    monkeypatch.setattr(layer, "limit", 1000)
    chunks = (b"x" * 600 for _ in range(3))
    r = a.client.post("/api/auth/login", content=chunks, headers={"content-type": "application/json"})
    assert r.status_code == 413


@pytest.mark.docling
def test_document_processing_does_not_fetch_external_links(tmp_path):
    """SSRF guard: a DOCX/XLSX that references a remote image must not cause a request."""
    import http.server
    import threading

    import docx
    from docx.opc.constants import RELATIONSHIP_TYPE

    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/leak.png"
    d = docx.Document()
    d.add_picture(io.BytesIO(_tiny_png()))
    rid = d.part.relate_to(url, RELATIONSHIP_TYPE.IMAGE, is_external=True)
    blip = d.element.body.xpath(".//a:blip")[0]
    ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    del blip.attrib[ns + "embed"]
    blip.set(ns + "link", rid)
    d.add_paragraph("Invoice No: 1")
    d.save(tmp_path / "x.docx")
    from app.extraction.runner import extract_ir

    extract_ir(str(tmp_path / "x.docx"))
    server.shutdown()
    assert hits == []


def _tiny_png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    return buf.getvalue()
