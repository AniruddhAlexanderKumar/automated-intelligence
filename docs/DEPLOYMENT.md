# Deployment
## What can run where
| Part | Needs | Vercel? |
|---|---|---|
| Frontend (static) | any static host, or the API container itself | yes |
| API | Python process, PostgreSQL, file or S3 storage | not as configured |
| Worker | long-running process, >1.25 GB per document, model files | no |

The repository's Dockerfile serves the frontend and API from one origin, so a single server needs no separate
frontend host. A frontend deployed to Vercel alone (root directory `frontend`) is a preview: it shows that no
server is connected and disables sign-up. To connect it later, add a rewrite of `/api/(.*)` to the server's
HTTPS URL in `frontend/vercel.json` (keeps one origin, no CORS). Note that Vercel's proxy has its own request
size limits, so test large uploads. Vercel's Hobby plan is for non-commercial use only; a product for sale
needs Pro (US$20/month) or another host.

## Indicative monthly cost (checked December 2026, excluding taxes)
| Option | Cost |
|---|---|
| Hetzner CX23, 2 vCPU/4 GB, with IPv4 and backups (EU region; availability has been limited) | about €7.10 |
| DigitalOcean 2 vCPU/4 GB, Bangalore, with weekly backups | about US$28.80 |
| Domain, transactional email, off-server backup storage | extra, not priced here |

## Single server with Docker Compose
Minimum 2 vCPU, **4 GB RAM**, 20 GB disk.
1. `cp .env.example .env`; set `SECRET_KEY`, `POSTGRES_PASSWORD`, `PUBLIC_URL`.
2. `docker compose up -d --build` (migrations run automatically).
3. Put a TLS reverse proxy (Caddy, nginx, a cloud load balancer) in front of `127.0.0.1:8000`.
4. Production: `ENVIRONMENT=production`, `EMAIL_BACKEND=smtp`, `REQUIRE_MALWARE_SCAN=true`,
   `CLAMAV_HOST=clamav`, and `docker compose --profile scan up -d`.

This is not a serverless app: the worker is long-running and needs gigabytes of memory, so platforms such as
Vercel cannot host it. Use a VM or a container service.

Scale: `docker compose up -d --scale worker=N` (about 3 GB per worker).

The API sees the proxy's address; configure uvicorn `--proxy-headers --forwarded-allow-ips` for correct
per-IP rate limits.

## Razorpay (test mode)
Create Plans in the Razorpay **Test** dashboard, set key id/secret, plan ids and webhook secret, and point a
webhook at `https://<host>/api/webhooks/razorpay` with the `subscription.*` and `payment.failed` events.
Verify a full checkout and cancellation yourself: this has not been done against Razorpay.

## Backup and restore
```bash
docker compose exec -T db pg_dump -U automated -Fc automated > db-$(date +%F).dump
docker compose run --rm -T --no-deps api tar -C /data -czf - storage > files-$(date +%F).tgz
# restore into an empty deployment (stop api and worker first)
docker compose exec -T db pg_restore -U automated -d automated --clean --if-exists < db.dump
docker compose run --rm -T --no-deps api tar -C /data -xzf - < files.tgz
```
Encrypt backups, keep copies off the server, and rehearse a restore. These commands have not been rehearsed
as part of this build.
