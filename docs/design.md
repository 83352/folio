# Design and implementation gates

## Integration research, 6 December 2026

Upstream repository activity was checked through the GitHub API. A recent push is a maintenance signal, not an uptime guarantee. All linked-device choices depend on WhatsApp's private protocol. None guarantees a full archive or protection against account restrictions.

| Candidate | Group and media path | ARM64 evidence and deployment considerations | Licensing and maintenance |
|---|---|---|---|
| [GoWA](https://github.com/aldinokemal/go-whatsapp-web-multidevice) | Device API, signed message webhooks, group metadata, edits and revocations. Automatic media download defaults on. | [Docker workflow](https://github.com/aldinokemal/go-whatsapp-web-multidevice/blob/main/.github/workflows/build-docker-image.yaml) builds linux/arm64. Requires a second service and explicit filtering/storage settings. | MIT, pushed Dec 6 |
| [WAHA](https://github.com/devlikeapro/waha) | QR, groups, events and media through HTTP. Capabilities vary by engine and Core/Plus edition. | [Installation documentation](https://waha.devlike.pro/docs/how-to/install/). The [build matrix](https://github.com/devlikeapro/waha/blob/core/.github/workflows/build.yaml) includes linux/arm64 for selected builds. Browser engines add memory and restart complexity. | Apache-2.0 Core, separate Plus terms, pushed Dec 2 |
| [Evolution API](https://github.com/EvolutionAPI/evolution-api) | Baileys provider for personal accounts, media storage and webhooks. Cloud API mode serves a different account model. | Node stack with database and optional integrations. The [publish job](https://github.com/EvolutionAPI/evolution-api/blob/main/.github/workflows/publish_docker_image.yml) targets linux/arm64. | Upstream describes Apache-2.0 with additional brand and notification conditions, pushed Dec 2 |
| [Baileys](https://github.com/WhiskeySockets/Baileys) | Node WebSocket client, application manages credentials, group queries, media downloads and reconnect policy. | Node runs on ARM64. Native dependency installation needs a release-specific test. | Historically MIT. GitHub did not report a root license on the inspected branch. Verify the chosen package license. Pushed Dec 6 |
| [whatsmeow](https://github.com/tulir/whatsmeow) | Go library for linked devices, incoming messages, group metadata and media. Application owns filtering and persistence. | Go builds for ARM64. SQLite driver/toolchain choice matters. | MPL-2.0, pushed Dec 2 |
| [Neonize](https://github.com/krypton-byte/neonize) | Python bindings for whatsmeow, direct event callbacks and explicit downloads. | [PyPI 0.12.4](https://pypi.org/project/neonize/0.12.4/#files) lists manylinux2014 aarch64 and x86_64 wheels. No browser or additional HTTP service. | Apache-2.0 wrapper, underlying MPL library. Pushed Nov 20 |

Choose Neonize for an early allowlist check inside the callback. Reuse FastAPI, SQLite WAL, Tesseract/Poppler and local OOXML parsing. Use a single-host SQLite database in place of PostgreSQL for the single owner. A private volume and short transactions support separate capture, worker and web processes. Avoid a public integration API. Store device keys separately from academic data.

## Data flow and schema

Phone → linked device → selected group gate → immutable source revisions → durable extraction and analysis → source-linked items and tasks → digest snapshot and delivery outbox → personal channels. The dashboard also reads snapshots directly. Treat sender names, documents, captions and model results as data. The model receives no executable tools.

Groups hold selection and display name. Messages retain group, sender, timestamp, upstream ID, quoted ID, revision and processing state. Blobs are content-addressed. Items link back to source revisions. Digests freeze counts and text and mark included records transactionally. Jobs retain attempts, retry time and error class. Connection state and gaps survive restarts. Config and usage counters survive process restarts. All dates are UTC internally with Asia/Kolkata as the initial display and schedule zone.

## Phases and acceptance gates

1. Inspect installed protobufs and callbacks, exercise realistic event fixtures, and verify filtering and replay. Live pairing, group enumeration, restart without pairing and disconnect/replay need the owner's phone.
2. Test schema validation, provider failures, database retry state, digest boundaries, and delivery outbox before enabling scheduled external delivery.
3. Test actual parsing and content hashing, size limits and explicit unsupported-media failures before trusting attachment results.
4. Track sourced tasks and corrections. Require evidence for dates and confirmation for uncertain calendar exports.
5. Provide authenticated responsive pages, selection, search and editing through the same backend.
6. Validate offline flows, document deployment, restore, risk and live acceptance. Exercise on the real ARM host before relying on capture.

## Failure model

WhatsApp can unlink, throttle, change the protocol or omit history. A device-level store may hold account-wide cryptographic/session metadata even when the academic database excludes other chats. An interrupted attachment can expire upstream. Model errors, rate limits, missing OCR languages and ambiguous dates require visible review. Delivery after an ambiguous network acknowledgment can duplicate an external notification. Do not imply exactly-once delivery. An acknowledged gap remains historically relevant. First launch starts coverage at pairing and selection, not at group creation.
