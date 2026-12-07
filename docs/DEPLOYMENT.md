# Deployment

`docker-compose.yml` is the **local development** stack: default passwords, database and Redis ports open,
debug-friendly settings. Don't run it on the internet. This guide covers two production setups:

- **A. One server** with `docker-compose.prod.yml`: HTTPS by Caddy, everything else on a private network.
  Simplest; good for a personal or small deployment.
- **B. Managed services**: frontend, backend and worker on app platforms; managed Postgres (with pgvector),
  Redis and object storage. More moving parts, less to operate yourself.

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| P[Caddy or platform edge]
    P --> F[Next.js frontend<br/>serves pages, proxies /api/v1]
    F -->|private| B[FastAPI backend]
    W[arq worker<br/>resume processing, ingestion cron] --> DB
    B --> DB[(PostgreSQL 16<br/>+ pgvector)]
    B --> R[(Redis<br/>queue, rate limits, locks)]
    W --> R
    B --> S[(Resume files<br/>volume or S3)]
    W --> S
    B -.->|HTTPS| L[AI provider<br/>OpenRouter]
    W -.->|HTTPS| J[Job providers]
```

Only the frontend is public. The browser talks to the frontend's `/api/v1` route, which forwards to the
backend server-side: the refresh cookie stays first-party and no backend URL or key reaches the browser.

## What the backend checks at startup (`ENVIRONMENT=production`)

It **refuses to start** if `SECRET_KEY` or `JWT_SECRET_KEY` are missing, defaults or shorter than 32
characters, if `CORS_ORIGINS` is `*`, or if `DEMO_JOBS_ENABLED=true`. It **logs warnings** if
`FRONTEND_URL` isn't https (refresh cookies are `Secure` in production), if CORS still allows localhost, if
files are stored on local disk, or if no AI provider is configured.

## A. One server (`docker-compose.prod.yml`)

Needs: a Linux VM with Docker (2 vCPU / 4 GB RAM is comfortable; the embedding model uses about 300 MB), a
domain name, ports 80 and 443 open.

**Quickest path:** on a fresh Ubuntu server, run
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/vedantdubey2407/careerpilot-ai/main/deploy/setup-server.sh)
```
It installs Docker, opens ports 80/443 in the server's own firewall, generates secrets on the server, asks for
your admin email and AI key (hidden input), offers a free `<ip>.sslip.io` address if you have no domain, and
starts the stack. The cloud provider's firewall (security list / network security group) still has to allow
ports 80 and 443. The manual steps below do the same thing.

1. Point the domain's DNS A/AAAA record at the server.
2. On the server:
   ```bash
   git clone https://github.com/vedantdubey2407/careerpilot-ai.git && cd careerpilot-ai
   cp .env.production.example .env.production
   # Fill in every value. Generate secrets with:
   python3 -c "import secrets;print(secrets.token_urlsafe(48))"
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
   ```
3. Caddy gets a Let's Encrypt certificate for `DOMAIN` on first start. Open `https://<your domain>`.
4. Load postings once (the worker then refreshes every `INGEST_SCHEDULE_HOURS`):
   ```bash
   docker compose -f docker-compose.prod.yml exec backend python -m app.cli ingest
   ```

Startup order is enforced: database and Redis healthy, then migrations (`migrate` runs
`alembic upgrade head` and exits), then backend and worker, then frontend, then Caddy. Every service
restarts on failure. Shutdown is graceful: the backend drains requests for 20 s, the worker finishes its
current job within 60 s.

**Updating:**
```bash
git pull
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
```
Migrations run automatically before the new backend starts. They're written to apply cleanly to existing
data; never run `alembic downgrade` against production.

## B. Managed services

| Part | Options | Notes |
|---|---|---|
| Frontend | Vercel, Render, Fly.io, any Node 22 host (Docker image or `next build` standalone) | Set `BACKEND_INTERNAL_URL` to the backend's URL. The proxy route runs server-side, so the backend URL never reaches the browser |
| Backend | Render, Railway, Fly.io, Cloud Run, ECS (the `backend` Docker image) | Port 8000. Health check `/health`, readiness `/ready` |
| Worker | Same platform as the backend, same image, command `arq app.workers.settings.WorkerSettings` | Run **one** instance (it owns the ingestion schedule). Needs the same environment as the backend |
| Migrations | A release/pre-deploy command: `alembic upgrade head` | Must finish before the new backend version starts |
| PostgreSQL | Neon, Supabase, AWS RDS / Aurora, Google Cloud SQL, Azure Flexible Server | **pgvector must be available** (all of these offer it). Use the `postgresql+asyncpg://` URL scheme. Postgres 15+ |
| Redis | Upstash, Redis Cloud, ElastiCache, Memorystore | `rediss://` for TLS. Used for the job queue, rate limits and chat locks; small instance is enough |
| Files | AWS S3, Cloudflare R2, Backblaze B2, MinIO | `STORAGE_PROVIDER=s3`, bucket, region, keys, and `OBJECT_STORAGE_ENDPOINT` for non-AWS stores. Keep the bucket private |

Platform notes:
- **Embedding model:** downloaded on first use into `EMBEDDING_CACHE_DIR`. Give backend and worker a
  persistent disk for it, or the ~90 MB download repeats on every deploy.
- **Serverless platforms** that freeze idle containers can't run the worker's schedule; use an always-on
  instance for the worker.
- **Timeouts:** assistant answers stream for up to a few minutes on slow models. The frontend proxy allows
  300 s; make sure the platform's request timeout is at least that.
- **Database connections:** each backend and worker process keeps a small pool. If your provider limits
  connections (Neon free tier, for example), use its pooler endpoint.

## Production environment checklist

- [ ] `ENVIRONMENT=production`, strong unique `SECRET_KEY` and `JWT_SECRET_KEY` (32+ characters)
- [ ] `FRONTEND_URL` and `CORS_ORIGINS` set to the public https origin
- [ ] `DATABASE_URL`, `REDIS_URL` point at private or TLS endpoints with strong passwords
- [ ] `STORAGE_PROVIDER=s3` (or the uploads volume is backed up)
- [ ] AI provider key, `LLM_MODEL` (a tool-calling model) and a fallback model
- [ ] At least one job provider configured; `DEMO_JOBS_ENABLED=false`
- [ ] `ADMIN_EMAILS` set to the operators' emails
- [ ] Secrets stored in the platform's secret manager or a root-only `.env.production`, never in git

## Backups and recovery

- **Database** (everything except files): daily `pg_dump`, kept off the server. Single-server setup:
  ```bash
  docker compose -f docker-compose.prod.yml exec -T db pg_dump -U careerpilot -Fc careerpilot > backup-$(date +%F).dump
  # restore into an empty database:
  docker compose -f docker-compose.prod.yml exec -T db pg_restore -U careerpilot -d careerpilot --clean < backup.dump
  ```
  Managed databases have point-in-time recovery; switch it on.
- **Files:** the `uploads` volume, or bucket versioning on S3/R2.
- **Redis** holds nothing that can't be rebuilt (queue, counters, locks); no backup needed. The assistant's
  conversation state is in Postgres.
- Test a restore before you need one.

## Monitoring

- `GET /health` (process up) and `GET /ready` (database, pgvector, Redis reachable; integration status).
- Logs are JSON on stdout, with request ids, and never contain passwords, tokens, resume text or prompts.
- AI usage and failures: `python -m app.cli usage --days 7`, or `/api/v1/analytics/ai-usage/all` for admins.
- Job ingestion: `python -m app.cli sources` and the `ingestion_runs` table.

## Scaling

- The backend is stateless (sessions are JWTs, rate limits and locks in Redis): run as many instances as
  needed behind the load balancer. Each instance keeps its own small in-memory cache of market statistics,
  which resets when postings change.
- Keep one worker for the ingestion schedule; add more only for resume-processing throughput.
- Vector search uses an HNSW index. Tens of thousands of postings are fine on a small database; above that,
  give Postgres more memory first.

## Security notes

- HTTPS only (HSTS is set by Caddy; platforms do it at their edge). The backend never needs a public port.
- Passwords are hashed with Argon2; access tokens are short-lived; refresh tokens rotate and live in an
  httpOnly cookie scoped to `/api/v1/auth`.
- Users can delete their account and everything in it (Settings). Memory is opt-in and deletable.
- Rotate `JWT_SECRET_KEY` to sign everyone out; rotate provider keys at the provider.
