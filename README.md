# Automated by Aᴷ — Automated Intelligence

**From documents to decisions.** Upload invoices, receipts and purchase orders; review what was extracted
next to the original; approve; export to Excel.

> Status: working MVP, **not yet production-ready**. Read [Known limitations](#known-limitations) before using real data.
> The hosted frontend, if deployed, is a preview only: no processing server is connected to it.

## What works
- Accounts, email verification, password reset, account settings, organisations, workspaces, invitations, 5 roles, audit log
- PDF, PNG, JPG, DOCX, XLSX upload with validation, duplicate detection, batches, cancel/retry
- Local extraction with [Docling](https://github.com/docling-project/docling) (no paid AI APIs)
- Split-screen review, line-item editing, change history, approval with validation checks
- CSV, XLSX, JSON, ZIP export of **approved documents only**, with formula-injection protection and column templates
- Search, filters, saved filters, tags, spend and processing analytics
- Server-side plan limits and Razorpay subscriptions (**test mode only, never run against Razorpay**)

## Measured accuracy (synthetic documents only)
40 layouts (20 invoice, 10 receipt, 10 purchase order, 8 of them scans, some multi-page), split in half before
any rule was changed. Only the tuning half's errors were inspected.

| | Header fields | Line-item cells | Numeric values |
|---|---|---|---|
| Tuning half, before changes | 79.0% | 92.6% | 93.5% |
| Tuning half, after (tuned on, **not** evidence of generalisation) | 98.3% | 99.0% | 100% |
| Holdout half, before | 72.1% | 59.7% | 65.2% |
| **Holdout half, after (best estimate)** | **76.5% (137/179)** | **92.7% (708/764)** | **97.7% (606/620)** |

Holdout: classification 20/20, processing failures 0/20, 36 header fields left blank, 6 wrong. The same author
wrote the documents and the rules, so real customer documents will probably do worse. None have been measured.
Details: [docs/EXTRACTION_PIPELINE.md](docs/EXTRACTION_PIPELINE.md).

## Quick start
```bash
cp .env.example .env    # set SECRET_KEY and POSTGRES_PASSWORD
docker compose up --build
# open http://localhost:8000  (verification links appear in: docker compose logs api)
```
The first build downloads several GB. Use a host with at least 4 GB of RAM: on a 2 GB machine, OCR of scans was killed for lack of memory.

## Tests
```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r backend/requirements-dev.txt
pytest                       # includes real-Docling tests; -m "not docling" to skip them
cd frontend && npm ci && npm test && npm run build
npm run e2e                  # needs the stack running with REQUIRE_EMAIL_VERIFICATION=false
cd .. && export PYTHONPATH=backend:.
python -m tests.samples.evaluate40                       # 40-layout accuracy, real Docling
python -m tests.samples.workflow_fixtures /tmp/fx        # then: FIXTURES=/tmp/fx npm run e2e (in frontend/)
```

## Known limitations
- Header-field extraction is rule-based and misses unfamiliar labels. Human review is required.
- Scans need more memory than digital files; a 2 GB host cannot process them alongside the app.
- English, Latin script only in testing. No Hindi/Marathi, handwriting or photo-of-paper testing.
- Never tested against a real Razorpay account or real SMTP server.
- ClamAV integration is written but has not been run against a ClamAV server.
- S3 storage is tested only against a mock (moto).
- No load or penetration testing; no monitoring or alerting stack.
- Not built: Google Sheets, accounting/ERP connectors, outbound webhooks, custom XLSX layouts beyond column choice.
- "Advanced" review (e.g. two-person approval) for Business is not built; all plans share one review workflow.
- The UI cannot yet create invitations by email unless SMTP is configured (the link is shown to the admin).

## Docs
[Architecture](docs/ARCHITECTURE.md) · [Extraction](docs/EXTRACTION_PIPELINE.md) · [API](docs/API.md) ·
[Deployment](docs/DEPLOYMENT.md) · [Security](docs/SECURITY.md) · [Licensing](docs/LICENSING.md)
