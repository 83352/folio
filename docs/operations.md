# Operations

## Live acceptance on the target host

1. Confirm Ubuntu architecture with uname -m (aarch64). Build and run Compose, then check docker compose ps and the three health checks. Check free space before importing large documents.
2. Pair the device and select a consented test group. Verify one existing group is initially unchecked. Wait for the groups list refresh (up to a minute).
3. Observe test messages in both groups, a reply, an edit and a deletion. Confirm only selected-group records are stored. Verify IDs and timestamps against the phone. Have a participant confirm the device did not send a group message or a read receipt.
4. Restart capture. Check it reconnects without another QR and selections remain. Briefly stop capture, arrange one message during the outage, then start capture. Compare the phone and stored revisions. Inspect the gap even if history replays the message. Replayed events should not duplicate records.
5. Use a harmless PDF, a scanned timetable, an English screenshot, a spreadsheet and a voice note. Verify extracted facts against originals. Confirm unsupported or expired media causes a visible failure.
6. Set a test digest time a few minutes ahead. Check the dashboard, your personal Telegram chat and the next snapshot boundary. Disable AI temporarily and confirm an incomplete digest names the backlog. Restore settings, retry, and verify delayed results appear in a later report.
7. Check an explicit deadline correction and cross-group duplicate. Manually complete a task. For Calendar, confirm an uncertain date on a private test calendar and check that repeated sync updates a single event.
8. Reboot the VPS and verify startup, ongoing message capture, digest history and private volume permissions. Only the owner can certify the phone, domain, provider credentials and final native deployment.

## Back up and restore

Use an encrypted disk for sensitive stored credentials and device databases. Oracle block-volume encryption protects underlying storage. Protect mounted data with host permissions and restrict Docker access. A local root or Docker administrator can read a running service's credentials. Compose env files are plaintext on the mounted filesystem. Store them on encrypted storage or inject secrets from a secret manager. The entry point accepts ADMIN_PASSWORD_FILE, AI_KEY_FILE, TELEGRAM_TOKEN_FILE, SMTP_PASSWORD_FILE and WEBHOOK_TOKEN_FILE in a Compose override. Keep Google key files outside the image and repository.

Install GnuPG on the host. Import the backup recipient's public key, verify its fingerprint and keep the private decryption key off-host. Run from the source directory:

```sh
export BACKUP_RECIPIENT='YOUR_VERIFIED_PUBLIC_KEY_FINGERPRINT'
scripts/backup.sh /private/backup/folio-2026-12-06.tar.gz.gpg
scripts/restore.sh /private/backup/folio-2026-12-06.tar.gz.gpg folio-restore-test
```

The backup briefly stops services, streams both volumes into GPG, and restarts previously running services. This creates a capture gap. Schedule backups with a host timer and use a fresh filename each time. Copy .env, any secret files, custom overrides and the deployed source revision separately into your encrypted recovery store. Restore checks for a fresh project, rejects unsafe archive paths and verifies SQLite integrity. If interrupted, keep the original volumes and pick a new empty project for the retry.

For a restore drill, inspect the restored DB offline. Start only the restored web service on a different loopback port to inspect the data. For production cutover, stop the original stack before starting the restored capture/worker; two copies of the same linked device can interfere and duplicate deliveries. Start the replacement using docker compose -p folio-restore-test up -d. Use that project name for future commands. Device sessions can expire or be invalidated even after a valid restore.

## Privacy and deletion

Get group members' consent and follow institutional rules before recording conversations, transcribing voice or sending content to an external provider. The linked device has account-wide protocol access. The application allowlist restricts academic records and downloads; the WhatsApp library maintains its own device and cryptographic state. Read-only behavior is implemented in application code. WhatsApp has no read-only linked-device permission.

Unofficial clients can break after protocol changes. WhatsApp can disconnect, restrict or ban an account despite passive use. Review the [WhatsApp Terms](https://www.whatsapp.com/legal/terms-of-service). GoWA, WAHA, Evolution's linked-device mode, Baileys and Neonize share this account risk. Missed-message replay depends on upstream availability.

Retention is based on local receipt time. When messages expire their sources, unreferenced items and files are pruned. Reports, delivery text and service logs age out separately. Loss of an unreported revision to retention is recorded as a gap. Export first if you need a longer history. Erase in Settings removes collected records and deselects groups. External deliveries, Google Calendar events, provider logs, device-session metadata and backup copies require separate deletion. For decommissioning, stop the stack and unlink the device from the phone. Delete volumes and backups only after verifying that you intend to permanently discard them.

## Troubleshooting

| Symptom | Check |
|---|---|
| Sign-in succeeds but login returns | Check HTTPS and Secure cookie handling. A second sign-in replaces the old session. |
| No groups or QR | Refresh Groups. Check capture heartbeat, DNS, clock, disk space and device link status. A QR expires quickly. A stale heartbeat indicates a stalled or stopped process. |
| Partial digest | Inspect gap intervals and job errors in System health. Compare affected periods with the phone. An empty summary during a gap cannot establish an empty group. |
| AI retries | Check key, model ID, base URL, quota, provider response schema and budget. IDs and exception classes are logged without prompt content. Retry from System health after correcting the cause. |
| Unclear deadline | Read the linked evidence and edit the task. Only independently matched literal dates are automatically promoted. Relative dates and incomplete dates can require manual entry. |
| No attachment text | Check declared size, file validity, container OCR languages and provider media opt-in. An upstream-expired attachment may require the original sender to share it again. |
| No private delivery | Verify channel selection, private recipient, credentials, TLS and delivery queue. A network interruption after acceptance can duplicate an external message. |
| Container unhealthy | Inspect docker compose logs --tail=100 and available disk/RAM. Restart the affected service after fixing the cause. Heartbeat health and linked-device connectivity are distinct. |
| Machine down at digest time | On recovery a catch-up snapshot includes unreported work. Multiple missed days are consolidated and identified. Queued work completed after a snapshot goes into a later snapshot. |
