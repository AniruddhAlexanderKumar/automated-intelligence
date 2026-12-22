# API
Interactive reference: `/api/docs` (OpenAPI at `/api/openapi.json`).

Auth: `Authorization: Bearer <session token>` from `POST /api/auth/login`, or `x-api-key` (Professional:
30 requests/min; Business: 120/min). API keys are scoped to one organisation.

```bash
curl -H "x-api-key: $KEY" -F workspace_id=$WS -F files=@invoice.pdf $BASE/api/orgs/$ORG/documents
curl -H "x-api-key: $KEY" $BASE/api/orgs/$ORG/documents?status=approved
curl -H "x-api-key: $KEY" -H 'content-type: application/json' \
  -d '{"document_ids":["..."],"format":"xlsx"}' $BASE/api/orgs/$ORG/exports   # returns an expiring url
```
| Endpoint (under `/api/orgs/{org}`) | Purpose |
|---|---|
| `POST /documents`, `GET /documents` | Upload; search (`q, supplier, doc_type, status, tag, date_from, date_to, min_total, max_total`) |
| `GET/PATCH /documents/{id}` | Detail; correct fields (send `version`) |
| `POST /documents/{id}/approve`, `/retry` | Approve; retry a failed job |
| `GET /batches`, `POST /batches/{id}/cancel` | Progress and cancellation |
| `POST /exports`, `GET /exports` | Create and list exports |
| `GET /analytics`, `/team`, `/audit`, `/billing` | Reporting and administration |

Exports contain approved documents only. `PATCH /api/auth/account` changes name or password.

Razorpay webhook: `POST /api/webhooks/razorpay` (HMAC-verified, idempotent).
