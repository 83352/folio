# HTTP API

Authenticate with POST /api/login and JSON containing password. Include X-Academic-Request: 1 on every mutation. Browsers store the expiring HttpOnly, SameSite=Strict session cookie. Login replaces the previous admin session. HTTPS is required with the default Secure cookie. The app does not enable cross-origin requests.

The running app provides the full generated request schemas at **GET /api/openapi.json** after login. Responses are JSON except file downloads, the QR PNG and static resources.

| Method | Path | Operation |
|---|---|---|
| GET | /live | Public process liveness |
| POST | /api/login, /api/logout | Start/end administrator session |
| GET | /api/health | Capture/worker heartbeats, gaps, counters, failures, logs, delivery and usage |
| GET | /api/groups, /api/qr | Discover group metadata and current pairing QR |
| PUT | /api/groups/{jid} | Set selected boolean |
| GET | /api/messages | q, id, offset. Returns 100 captured revisions per page |
| GET | /api/attachments | q, offset. Searches filename and extracted text |
| GET | /api/attachments/{id} | Download bytes by source ID |
| GET | /api/items, /api/digests | Source-linked items and historical snapshots |
| PUT | /api/items/{id} | Edit title, deadline, status and confirm_calendar |
| GET, PUT | /api/settings | Read or replace nonsecret preferences |
| POST | /api/retry | Requeue recoverable failed records after fixing the cause |
| GET | /api/export | Download structured academic data and extracted content. Binary originals use the attachment route |
| POST | /api/erase | Deselect groups and erase local collected records. Requires confirmation equal to DELETE COLLECTED DATA |

A source ID identifies an immutable local revision. The corresponding message contains its original WhatsApp group JID and message ID. Keep these together for verification. A deleted source may no longer be visible on the phone.
