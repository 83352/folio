# Folio (academic)

Private assistant that reads selected WhatsApp class groups and turns them into tasks, a daily digest and a searchable archive. It is a single-owner PWA at folio.tejam.tech, behind Pangolin SSO plus an admin password.

## Layout
- `app/capture.py`: Neonize WhatsApp capture (container `capture`). Group list refreshes weekly or on the Settings button (`GROUPS_EVERY`). AI model: `AI_MODEL` in `.env` (gemini-3.5-flash-lite; 2.5 is closed to new keys).
- `app/worker.py`, `analysis.py`, `ai.py`, `notify.py`, `attachments.py`: the AI extraction, digests and deliveries (ntfy, email, telegram, webhook, push).
- Digests run at up to 6 times a day (`cfg.schedules`). The marker is the setting `schedule_slot` (`YYYY-MM-DD HH:MM`). The ntfy URL comes from `cfg.ntfy_url`, or env `NTFY_URL` when that is empty.
- `app/web.py`: the FastAPI dashboard API. Sign-in uses the `sessions` table (newest 10 kept) and a per-IP lockout in `logins`. `/api/meta` serves the category and channel lists to the frontend. `app/webpush.py`: RFC 8291 web push with VAPID.
- `app/db.py`: SQLite WAL, `retry()`, and the shared helpers (`parse_deadline`, `deadline_end`, `local_now`, `selected_groups`, `compact`). Migrations are in `app/migrations/NNN.sql` (latest 006: sessions, logins, FTS5 `blobs_fts`).
- `app/static/`: a no-build frontend. Design rules are in `DESIGN.md`.
- `tests/`: pytest. `requirements-dev.lock` adds pytest on top of `requirements.lock`.

## Run / test / deploy
- Deploy:
  1. On the VPS, keep `~/academic-folio/compose.yaml` (it has the pangolin network and VAPID env). Never overwrite it.
  2. Sync `app/`, `Dockerfile`, the lock files and `tests/` with tar over ssh.
  3. Run `docker compose build && docker compose up -d`.
- Tests: in the built image, pip-install `requirements-dev.lock` (minus the `-r` line) into `/tmp/dev`, then run `PYTHONPATH=/tmp/dev:/opt/folio pytest /tests`.
- Health: `docker exec traefik wget -qO- http://academic-folio-web-1:3000/live`.
- UI check without the backend: mock server in a scratch dir, plus `impeccable shot`.

## Conventions
- Non-GET API calls need the header `X-Academic-Request: 1`. CSP is `default-src 'self'`: no inline scripts or styles.
- Line endings are mixed: `analysis.py`, `db.py`, `notify.py` and `worker.py` use CRLF, and the rest use LF. Keep each file's existing endings. Files must be UTF-8: a stray cp1252 `·` in `worker.py` once broke every import.
- Back up both the data volume and the code before a deploy. Never print `.env` values.
- Review findings and pending decisions are in `FOLIO-REVIEW.md`. The current status is in `handoff.md`.
