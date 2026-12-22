# Security
## In place
- Argon2id passwords; random session tokens stored as SHA-256 hashes; reset revokes sessions
- Login/registration/reset and API rate limits; role checks and tenant scoping on the server
- Content-based upload validation, size/page/pixel limits, zip-bomb, path and macro rejection
- Server-generated storage keys; no public object URLs; signed export links expire (5 min default)
- Extraction in a child process with secrets removed, timeout and memory ceiling; worker on an internal
  Docker network, non-root, capabilities dropped
- CSP, nosniff, no-referrer, HSTS in production; spreadsheet formula neutralisation
- Razorpay signature checks, event idempotency; no card data handled; live keys refused
- Cancelled or deleted documents cannot be revived by a worker that was already processing them
- Uploads are capped even when sent without a Content-Length header
- Over-limit organisations (after a downgrade) are read-only for non-owners
- SSRF: the app fetches no user-supplied URLs; a test confirms a DOCX linking a remote image causes no request
- Retention setting, document and organisation deletion, audit log
- No document is sent to any external AI service or used for training

## Gaps to close before real customer data
- No penetration test. Process isolation is not a kernel sandbox (consider gVisor/seccomp).
- Encryption at rest is left to disk/bucket settings; TLS must be provided by your proxy.
- No MFA, no account lockout beyond rate limiting.
- Session token is held in browser sessionStorage (readable by script if XSS were found).
- Upload parsing checks (pdfium/Pillow page count and verification) run in the API process.
- ClamAV is off by default.
- Deleted documents persist in backups and in previously generated exports until those expire under retention.
  Change history of a deleted document is removed with it; the audit entry (with filename) remains.
- `pip-audit` (2026-12-22): Pillow 13.0.0, CVE-2026-137940, no fixed version listed. It affects `ImageMath`
  divide/modulo, which this code does not call. `npm audit`: 0 findings.
- Failed sign-ins are rate-limited but not written to the audit log.
- Malware scanning must not be advertised until ClamAV has been run and tested.
- India DPDP Act obligations (notice, consent, breach reporting, processor terms) need legal review.
