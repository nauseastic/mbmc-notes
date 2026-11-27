# MBMCnotes — backend

College notes/assignments sharing API. Students browse
Faculty → Semester → Subject → notes|assignments, submit material,
verifiers approve/reject in moderator mode. See `planning/` for the
full requirements, data model, flows, and build plan.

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
| `POSTGRES_DB/USER/PASSWORD/HOST/PORT` | switch to Postgres when `POSTGRES_DB` set | SQLite `db.sqlite3` |
| `EMAIL_HOST/PORT/USER/PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | SMTP; unset = console backend | console |
| Media | local `media/pending/` (queue) + `media/published/` | S3-ready via django-storages later |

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

List endpoints are paginated (`?page=`, `?page_size=` up to 100).
