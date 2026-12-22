"""Tests run against a real PostgreSQL: TEST_DATABASE_URL, or an embedded server from pixeltable-pgserver."""
import os
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="automated-tests-"))
url = os.environ.get("TEST_DATABASE_URL")
if not url:
    import pixeltable_pgserver

    server = pixeltable_pgserver.get_server(TMP / "pg")
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")

os.environ.update(DATABASE_URL=url, STORAGE_PATH=str(TMP / "storage"), STORAGE_BACKEND="local",
                  SECRET_KEY="test-secret-key-not-for-production-0123456789", REQUIRE_EMAIL_VERIFICATION="false",
                  RAZORPAY_KEY_ID="rzp_test_dummy", RAZORPAY_KEY_SECRET="test_key_secret",
                  RAZORPAY_WEBHOOK_SECRET="test_webhook_secret", RAZORPAY_PLAN_STARTER="plan_test_starter",
                  CLAMAV_HOST="", REQUIRE_MALWARE_SCAN="false", FRONTEND_DIST=str(TMP / "none"))

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import Base, engine, new_session  # noqa: E402
from app.main import app  # noqa: E402

Base.metadata.drop_all(engine())
Base.metadata.create_all(engine())


@pytest.fixture(autouse=True)
def clean_db():
    yield
    with engine().begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())


@pytest.fixture
def client():
    return TestClient(app)


class Account:
    def __init__(self, client, email, org_name):
        self.client = client
        body = {"email": email, "name": email.split("@")[0], "password": "correct-horse-battery"}
        assert client.post("/api/auth/register", json=body).status_code == 201
        token = client.post("/api/auth/login", json=body).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}
        if org_name:
            made = self.post("/api/orgs", json={"name": org_name}).json()
            self.org, self.workspace = made["id"], made["workspace_id"]

    def get(self, url, **kw):
        return self.client.get(url, headers=self.headers, **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self.headers, **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self.headers, **kw)

    def url(self, path, org=None):
        return f"/api/orgs/{org or self.org}{path}"

    def upload(self, *items):
        """items: (filename, bytes)"""
        return self.post(self.url("/documents"), data={"workspace_id": self.workspace},
                         files=[("files", item) for item in items])

    def set_plan(self, plan):
        with new_session() as db:
            db.get(m.Organisation, self.org).plan = plan
            db.commit()


@pytest.fixture
def account(client):
    return lambda email="owner@example.com", org="Acme Books": Account(client, email, org)


class FakeSandbox:
    """Stands in for Docling in fast tests. Reads lines written after the PDF header by make_pdf()."""

    def extract(self, path, *args):
        data = Path(path).read_bytes()
        if b"EXPLODE" in data:
            from app.extraction.sandbox import ExtractionError

            raise ExtractionError("simulated parser crash", retryable=False)
        lines = [t.decode() for t in data.split(b"%%TEXT\n")[1].split(b"\n") if t]
        return {"engine": "fake", "previews": [], "tables": [], "pages": [{"width": 600, "height": 800, "lines": [
            {"text": t, "bbox": [50, 40 + i * 20, 300, 52 + i * 20], "ocr": False, "conf": None}
            for i, t in enumerate(lines)]}]}


def make_pdf(*lines: str) -> bytes:
    """A real one-page PDF, with the text repeated in a trailer comment for FakeSandbox."""
    import io

    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, invariant=1)
    for i, line in enumerate(lines):
        c.drawString(50, 800 - i * 20, line)
    c.save()
    return buf.getvalue() + b"%%TEXT\n" + "\n".join(lines).encode() + b"\n"


def invoice_pdf(number="INV-1", total="118.00", subtotal="100.00", supplier="Deccan Office Mart"):
    return make_pdf("TAX INVOICE", supplier, f"Invoice No: {number}", "Invoice Date: 04-12-2026",
                    f"Subtotal: INR {subtotal}", "GST (18%): INR 18.00", f"Total: INR {total}")


def drain(sandbox=None):
    from app.worker import run_once

    sandbox = sandbox or FakeSandbox()
    while run_once(sandbox):
        pass
