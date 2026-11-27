# MBMCnotes — backend

College notes/assignments sharing API. Students browse
Faculty → Semester → Subject → notes|assignments, submit material,
verifiers approve/reject in moderator mode. See `planning/` for the
full requirements, data model, flows, and build plan.

## Documentation

- [`docs/API.md`](docs/API.md) — complete endpoint reference: auth, error
  codes, rate limits, pagination, request/response shapes, curl examples.
- [`docs/FRONTEND.md`](docs/FRONTEND.md) — frontend integration guide: token
  handling, uploads/downloads, route map, TypeScript types, CORS notes.

## Quickstart

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_catalog --demo   # sample faculties
python manage.py runserver
python manage.py test                  # 37 tests, 1 skipped on SQLite
```

### Postgres (recommended for dev parity)

```bash
docker compose up -d db
POSTGRES_DB=mbmcnotes POSTGRES_USER=mbmcnotes POSTGRES_PASSWORD=mbmcnotes \
  python manage.py migrate
```

SQLite dev has one caveat: `select_for_update()` is a no-op there, so the
4GB queue-cap lock only truly serializes on Postgres. The concurrency test
(`apps/submissions/test_race.py`) therefore runs only against Postgres.

## Env vars

| Var | Purpose | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` / `DJANGO_DEBUG` / `DJANGO_ALLOWED_HOSTS` | core | insecure dev / `1` / `*` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | scheme + host for Django admin CSRF (prod) | unset |
| `DJANGO_CORS_ALLOWED_ORIGINS` | frontend origins allowed to call the API directly | localhost any port in DEBUG, none in prod |
| `POSTGRES_DB/USER/PASSWORD/HOST/PORT` | switch to Postgres when `POSTGRES_DB` set | SQLite `db.sqlite3` |
| `EMAIL_HOST/PORT/USER/PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | SMTP; unset = console backend | console |
| `CACHE_BACKEND` / `LOG_LEVEL` | throttle cache (`locmem`/file) / log verbosity | auto / `INFO` |
| Media | local `media/pending/` (queue) + `media/published/` | S3-ready via django-storages later |

### Configuration explained

**`DOMAIN`** (production compose) — the public hostname Caddy serves. Caddy uses
it to obtain a TLS certificate automatically and reverse-proxies to the app.
It must match the DNS record, `DJANGO_ALLOWED_HOSTS`, and
`DJANGO_CSRF_TRUSTED_ORIGINS`. Use `DOMAIN=:80` for a plain-HTTP local smoke
test (`localhost` makes Caddy use an internal self-signed cert).

**`DJANGO_SECRET_KEY`** — the server's cryptographic signing secret. Django uses
it for signed sessions/cookies and CSRF protection, and SimpleJWT uses it as the
default JWT signing key. If it leaks, tokens and sessions can be forged; if it
changes, every existing session and JWT is invalidated (all users log in again).
Generate a 50+ character random value, keep it only in `.env`/a secret manager,
and never commit it. With `DJANGO_DEBUG=0` the app refuses to start while the
dev placeholder is in place.

**SMTP** — outbound email for verification links, password-reset links, and
approve/reject notifications. With no `EMAIL_HOST`, Django prints emails to the
console (good for dev). Production should use the college relay or a
transactional provider with SPF/DKIM configured. Sending is synchronous, so a
slow SMTP server adds latency to registration, reset, and moderation requests.

**`DJANGO_CORS_ALLOWED_ORIGINS`** — only relevant when the frontend runs on a
different origin than the API (e.g. `http://localhost:5173` during development or
`https://app.example.com` in production). Comma-separated, scheme included. In
`DEBUG` with the variable empty, any localhost port is allowed automatically.
Same-origin deployments need nothing here. See `docs/FRONTEND.md` for a plain
explanation of origins/CORS.

## Key rules

- Uploads: pdf/jpg/png/webp/docx; image+docx 20MB, pdf 100MB; max 5 files / 100MB per submission.
- Pending queue capped at 4GB → `503 QUEUE_FULL`, nothing saved.
- Rejected submissions are hard-deleted 3 days after rejection; audit logs survive (SET_NULL + snapshot).
- Verifiers: same account + `is_verifier`, dual `normal|moderator` mode, folder-scoped queue. Verifier password resets are manual via `/api/admin/verifiers/reset-password`.
- Password reset bumps `token_version` — every previously issued JWT stops working immediately.
- Admin deletes (`/api/admin/faculties|semesters|subjects/<id>/`) return `409 HAS_CONTENT` when pending/approved content exists; add `?force=true` to confirm (files are removed from disk on cascade).
- Files are served only via permission-checked `GET /api/files/<id>` (approved → any verified user; pending → owner or scoped moderator). Do not expose `media/` directly from the web server.

## Ops

Daily purge (required — otherwise rejected files stay on disk) and token cleanup:

```cron
0 3 * * * cd /srv/mbmcnotes && python manage.py purge_rejected >> /var/log/mbmcnotes-purge.log 2>&1
30 3 * * * cd /srv/mbmcnotes && python manage.py cleanup_tokens >> /var/log/mbmcnotes-tokens.log 2>&1
```

Backup DB + media:

```bash
./scripts/backup.sh backups/
```

Monitoring: `GET /api/health` (no auth, DB-checked) and `GET /api/admin/queue-stats` (admin only).

Submission and moderation lists are paginated (`?page=`, `?page_size=` up to 100);
catalog and admin lists return plain arrays.

## Deploy (Docker + Caddy + Postgres)

Production stack: gunicorn (3 workers) behind Caddy (automatic HTTPS),
Postgres 18, and a cron sidecar for purge/cleanup/backups. Only Caddy
publishes ports (80/443); the database and app stay on the internal network.

1. Point a DNS `A`/`AAAA` record at the server and open ports 80 + 443.
2. Install Docker with the Compose plugin, then from the repo:

   ```bash
   cp .env.production.example .env
   # edit .env: DOMAIN, DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS,
   # DJANGO_CSRF_TRUSTED_ORIGINS, POSTGRES_PASSWORD, SMTP
   python -c "import secrets; print(secrets.token_urlsafe(64))"  # secret key
   docker compose -f docker-compose.prod.yml up -d --build
   ```

3. Create the first admin and (optionally) seed catalog data:

   ```bash
   docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
   docker compose -f docker-compose.prod.yml exec web python manage.py seed_catalog --demo
   ```

4. Verify:

   ```bash
   curl https://notes.example.com/api/health   # {"status":"ok","db":true}
   docker compose -f docker-compose.prod.yml ps # web should be healthy
   docker compose -f docker-compose.prod.yml logs -f web cron caddy
   ```

### Operations

- **Migrations** run automatically from the web entrypoint before gunicorn starts.
  Keep a single web replica; with more replicas, move migrations to a one-shot job.
- **Cron sidecar** (daily, container logs): `purge_rejected` 03:00,
  `cleanup_tokens` 03:30, backup 04:00.
- **Backups** land in `./backups/` on the host (`db-*.sql` + `media-*.tar.gz`),
  pruned after `RETENTION_DAYS` (default 14). Copy them off-host, e.g.:

  ```cron
  30 4 * * * rsync -a /srv/mbmcnotes/backups/ backup-host:/backups/mbmcnotes/
  ```

  Restore the DB with:
  `docker compose -f docker-compose.prod.yml exec -T db psql -U "$POSTGRES_USER" "$POSTGRES_DB" < backups/db-<ts>.sql`
- **Media** is a named Docker volume and is never served directly; downloads go
  through the permission-checked `/api/files/<id>` endpoint.
- **Upgrades:** `git pull && docker compose -f docker-compose.prod.yml up -d --build`.
- **Local smoke test:** set `DOMAIN=:80`, then open `http://localhost/api/health`.
