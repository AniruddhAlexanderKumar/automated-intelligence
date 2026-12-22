# Architecture
```
Browser (React) ──HTTPS──> FastAPI ──> PostgreSQL (metadata, results, queue, search)
                              │              ▲
                              ▼              │
                       Private storage <── Worker ──pipe──> Child process (Docling, no secrets)
```
| Path | Role |
|---|---|
| `backend/app/api` | HTTP routes |
| `backend/app/extraction` | `runner` (Docling → IR), `sandbox` (child process), `fields` (rules), `values` (parsing) |
| `backend/app/validation.py` | Business checks |
| `backend/app/worker.py` | Queue, retries, retention |
| `backend/app/billing.py` | Quotas, Razorpay |
| `config/plans.yaml` | Prices and entitlements |
| `frontend/` | React, TypeScript, Vite, Tailwind |

## Decisions
**Postgres queue instead of Redis.** The job row is written in the same transaction as the document, so none
is lost or orphaned; `FOR UPDATE SKIP LOCKED` lets several workers share it; one less service to run.
Revisit if queue throughput ever matters more than extraction time (seconds per document).

**Paperless-ngx not integrated.** It is GPL-3.0; its multi-user model is object permissions inside one
instance, not hard tenant isolation; and it would add a second OCR/storage stack. Storage, search and tags are
implemented here. No Paperless code is used. (One instance per customer could be revisited later.)

**Docling as a library in a separate process**, not `docling-serve`: fewer moving parts, and the parent can
enforce timeouts and memory limits. The process restarts when switching between digital and OCR pipelines,
because loading both exhausted a 2 GB machine.

**Hand-written shadcn-style components**, not the shadcn/ui generator.

## Tenancy
Every tenant table has `org_id`. Routes resolve membership first (`org_ctx`) and fetch objects with
`id AND org_id`; other tenants' IDs return 404. Storage keys are prefixed by organisation. Isolation is enforced
in the application; PostgreSQL row-level security is a sensible next layer and is not enabled.
Workspaces organise documents; they are **not** a permission boundary (roles apply to the whole organisation).

## Document states
`queued → processing → needs_review → approved`, or `failed` / `cancelled`. Editing an approved document
returns it to `needs_review`.
