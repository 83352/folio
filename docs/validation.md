# Validation record · 6 December 2026

| Check | Result |
|---|---|
| Python 3.12 Linux suite | 12 tests passed. The test client emits one upstream HTTPX deprecation warning. |
| Actual Neonize 0.12.4 native library | Created a private device SQLite database, connected far enough to generate a live pairing QR, and emitted a capture heartbeat. The worker ran concurrently and emitted its heartbeat. No account was paired. |
| Protocol fixtures | Exercised installed protobufs for incoming and replayed history, allowlist exclusion, millisecond normalization, edits and revocations. |
| Queue and data integrity | Exercised duplicate capture, rollback on unsupported evidence, retry persistence, budget rejection, delayed analysis across digest boundaries, retention gap reporting and backup/restore of fixture records. |
| Attachment processing | Exercised hash deduplication, actual Word/PowerPoint/Excel XML extraction, rejection of unsafe XML, OCR on a generated image and rasterization/OCR on a scanned PDF. |
| Provider adapters | Tested Gemini and compatible HTTP contracts with synthetic responses, usage accounting and Retry-After. Live quota, quality, multilingual interpretation and delivery to personal channels require account credentials. |
| Browser | Exercised all nine authenticated routes with Chromium at 390 px, checked horizontal overflow, switched theme and signed out at desktop width. |
| Packaging | Compose configuration validated. The final x86-64 Docker image built using the workspace's trusted proxy CA as an ephemeral build secret. The workspace's 7.9 GB filesystem and Docker VFS storage driver ran out of space while creating the verification container. A full Compose runtime smoke test remains open. |
| ARM64 | Downloaded compatible ARM64/pure-Python wheels for the entire pinned dependency set. No native ARM64 machine was available. |

The acceptance steps in operations.md cover live group discovery, session reuse, reconnection, delivery, Google Calendar and the target host. The single worker runs scheduled checks between processing operations. Long OCR or API calls can delay a digest. A recovered digest snapshots all available unreported work and flags pending work and observed gaps. Exact matches can merge duplicates across groups. Paraphrases, source withdrawals and ambiguous dates can require manual reconciliation.
