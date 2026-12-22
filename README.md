# Automated Intelligence

**From documents to decisions.** Upload invoices, receipts and purchase orders; review what was extracted
next to the original; approve; export to Excel.

> Status: working MVP, **not yet production-ready**. Read [Known limitations](#known-limitations) before using real data.

## What works
- Accounts, email verification, password reset, organisations, workspaces, invitations, 5 roles, audit log
- PDF, PNG, JPG, DOCX, XLSX upload with validation, duplicate detection, batches, cancel/retry
- Local extraction with [Docling](https://github.com/docling-project/docling) (no paid AI APIs)
- Split-screen review, line-item editing, change history, approval with validation checks
- CSV, XLSX, JSON, ZIP export with formula-injection protection, column templates
- Search, filters, saved filters, tags, basic analytics
- Plan limits and Razorpay subscriptions (**test mode only**)

## Measured accuracy (synthetic documents only)
| Set | Docs | Header fields | Line-item cells |
|---|---|---|---|
| Development (extractor was tuned on these) | 13 | 135/136 (99.3%) | 120/120 |
| **Second unseen set (best estimate for new layouts)** | 10 | **66/100 (66.0%)** | 116/116 |
| First unseen set, before fixes | 11 | 82/114 (71.9%) | 116/120 |
| First unseen set, after fixes (no longer unseen) | 11 | 108/114 (94.7%) | 116/120 |

On the second unseen set, 31 header fields were left blank and 3 were wrong. No real customer documents
have been measured. See [docs/EXTRACTION_PIPELINE.md](docs/EXTRACTION_PIPELINE.md).

## Quick start
```bash
cp .env.example .env    # set SECRET_KEY and POSTGRES_PASSWORD
docker compose up --build
# open http://localhost:8000  (verification links appear in: docker compose logs api)
```
The first build downloads several GB. Give the worker at least 2 GB of free RAM (4 GB recommended).

## Tests
```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r backend/requirements-dev.txt
pytest                       # includes real-Docling tests; -m "not docling" to skip them
cd frontend && npm ci && npm test && npm run build
npm run e2e                  # needs the stack running with REQUIRE_EMAIL_VERIFICATION=false
python -m tests.samples.evaluate --set heldout2   # with PYTHONPATH=backend:.
```

## Known limitations
- Header-field extraction is rule-based and misses unfamiliar labels. Human review is required.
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
