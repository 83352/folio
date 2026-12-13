# Folio · Personal academic assistant

Folio captures explicitly selected WhatsApp groups, extracts text from documents and images, and turns academic announcements into searchable, source-linked tasks and daily digests. The default digest boundary is 20:00 Asia/Kolkata. Start with dashboard delivery and enable private notifications in Settings.

I built it because important PDFs and circulars in my class group got buried by the time I got home. It runs on my VPS and watches that group every day. Google Classroom support is next.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/folio-night.png">
  <img src="docs/screenshots/folio-day.png" alt="Folio's Today page: deadlines due this week and the latest digest (sample data)" width="100%">
</picture>

## Deploy on Ubuntu 24.04 ARM64

Install Docker Engine and the Compose plugin using the [Docker Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/). Keep the VPS firewall closed to the dashboard port. Use an encrypted host or encrypted block volume for the Docker data directory, device keys and configuration. The default Compose deployment uses named volumes and a loopback HTTP listener behind your existing HTTPS reverse proxy.

From the directory containing compose.yaml:

```sh
umask 077
cp .env.example .env
openssl rand -hex 32
```

Paste the generated value into ADMIN_PASSWORD in .env. Configure the provider in [Providers and delivery](docs/providers.md). An empty AI key lets you test capture locally. Analysis stays pending or failed until configured. Set DASHBOARD_PORT if 3000 is already occupied.

```sh
docker compose config -q
docker compose build
docker compose up -d
docker compose ps
docker compose exec worker tesseract --list-langs
```

Point the existing TLS virtual host to 127.0.0.1:3000. For example, inside a Caddy site block use `reverse_proxy 127.0.0.1:3000`. For a containerized proxy, attach **only web** to the existing proxy network and use its service name on port 3000. Keep COOKIE_SECURE=true on HTTPS. Use one replica per role. Only web has a host port. Keep Docker and its management socket restricted to trusted administrators.

1. Open the HTTPS dashboard and sign in. In **Groups**, refresh the connection, then scan the current QR using WhatsApp → Linked devices → Link a device. Refresh for a new QR if it expires.
2. Wait for group discovery, refresh, and select the groups you have permission to monitor. All groups initially start unchecked. Make a note of the selection time.
3. Let an ordinary incoming group message arrive. Check its text, upstream ID, sender and timestamp in **Messages**. Check that unrelated groups and direct chats did not enter the database.
4. Open **Settings** to select the AI provider, digest time, retention and channels. Check **System health** for errors. Search Messages by the numeric source reference shown in a digest.
5. Complete the [live acceptance checklist](docs/operations.md) on your VPS before depending on the daily report.

## What runs

A single Python image has three entry points. Capture owns the Neonize linked-device connection and device volume. The worker handles extraction, provider requests, scheduling, reminders, calendar sync and delivery. FastAPI serves the authenticated API and a small responsive JavaScript dashboard. SQLite WAL stores queued work and attachments on local persistent disk. Settings and digest snapshots survive container replacement. No separate database server, browser-based WhatsApp service or message broker is required.

| Document | Contents |
|---|---|
| [Research and design](docs/design.md) | Upstream comparison, stack, schema, phased plan and failure model |
| [Providers and delivery](docs/providers.md) | Gemini, local models, costs, Telegram, email, webhooks and optional calendar |
| [Operations](docs/operations.md) | Verification, backups, encrypted restore, security, consent and troubleshooting |
| [API](docs/api.md) | Endpoints, authentication and export |
| [Validation](docs/validation.md) | Executed tests and remaining live checks |

Run the tests with Python 3.12 on Linux. Native dependencies are listed in the Dockerfile.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
.venv/bin/python -m pytest -q
```
