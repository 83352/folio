# Providers and delivery

## AI

**Gemini** uses generateContent with a system instruction, a JSON response and application-side Pydantic validation. Set AI_KEY and AI_MODEL to a model enabled for your project. A dashboard model override takes precedence. Check current [model availability](https://ai.google.dev/gemini-api/docs/models) and [pricing](https://ai.google.dev/gemini-api/docs/pricing). Free quota availability and data-use terms depend on account, model and region.

**OpenAI-compatible** uses POST /chat/completions. Set AI_BASE_URL to the server base including /v1, select compatible in Settings and enter its model name. The server must accept the system role, max_tokens and temperature, return JSON text, and supply usage.prompt_tokens and usage.completion_tokens. An Ollama or llama.cpp server on the same private Docker network can provide this interface. Use its private service address. Container localhost refers to the worker itself. Install a multilingual model that fits the VPS RAM. No model weights are bundled.

**Attachments** are extracted locally first. The image includes Poppler, Tesseract with English OCR, antiword and catdoc. Word, PowerPoint and Excel OOXML are read directly. Office charts, embedded images, spreadsheet styles and complex mathematical layouts can require human review. A scanned PDF is rasterized a page at a time as needed. Text, OCR, and original files remain available for verification. URLs are analyzed as message text. Linked sites are not crawled.

Set ALLOW_MEDIA_AI=true with Gemini to permit image fallback and transcription of recognized Ogg/MP3 voice notes. This explicitly allows sending original media externally. MEDIA_MODEL can select a stronger model for this step. Keep it disabled for local-only processing. Unsupported, malformed, encrypted, oversized and unreadable files surface as failures. Nominal limits are 16 MiB per download, 40 PDF pages, 48 MiB expanded Office input and 48,000 extracted characters per source.

**Privacy and costs.** Only selected source text, snippets of same-group context and relevant prior item titles are submitted. Sender identifiers and group labels are excluded from the request metadata. Redaction of phone numbers and emails is best effort. Names and identifiers embedded in prose and media can survive. Batch size is up to six revisions from one group. Exact replay is deduplicated, extracted content is cached by SHA-256, and independently reusable dated notices can reuse a validated AI result.

Both price variables default to zero for local models or a confirmed free-only project. Before using a billed key, enter the model's input/output USD prices per million tokens. Use the highest prices of any enabled models. In Settings, enter daily and monthly USD ceilings. The worker reserves a conservative estimate before a call and reconciles reported usage. A failed or indeterminate call retains its reservation. Limits apply to this application and depend on accurate operator-entered prices. Configure billing limits in the provider account as well. A 429 defers processing and the queue remains visible. [Gemini API](https://ai.google.dev/api/generate-content) · [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat)

## Private delivery

Dashboard digests are always stored. Select external channels in Settings after setting the corresponding secrets and recreating services with docker compose up -d.

- Telegram uses TELEGRAM_TOKEN and a positive TELEGRAM_CHAT_ID for your private user chat. Start a chat with your bot first. Long reports are split to fit Telegram's message length limit. [Bot API](https://core.telegram.org/bots/api#sendmessage)
- Email uses implicit TLS SMTP with SMTP_HOST, SMTP_PORT (465 by default), SMTP_USER, SMTP_PASSWORD, SMTP_FROM and a private EMAIL_TO.
- Webhooks send HTTPS POST JSON containing id and text, plus Idempotency-Key and an optional bearer WEBHOOK_TOKEN. Deduplicate by id at the receiver. Choose a private endpoint you control.
- WhatsApp self-message delivery requires both ALLOW_SELF_MESSAGE=true and enabling whatsapp in Settings. The recipient is derived from the linked device's own account JID. There is no group-send endpoint.
- Urgent categories are independently configurable. Selecting high also includes high/urgent priority. Deadline reminders use the configured time zone, deduplicate by item and deadline, and can be disabled.

## Google Calendar

Create a private calendar, enable the Calendar API in your Google Cloud project, and share that calendar with a service account with permission to edit events. Set GOOGLE_CALENDAR_ID. Mount its JSON key only in the worker, e.g. in compose.override.yaml:

```yaml
services:
  worker:
    volumes:
      - ./secrets/calendar.json:/run/secrets/calendar.json:ro
```

Restrict the secrets directory and ensure UID 10001 can read the mounted key. A dated confirmed item automatically syncs when this integration is enabled. For ambiguous information, open Assignments, enter the reviewed date, check the calendar confirmation and save. Each item has a stable randomly generated Google-compatible event ID. Updates patch the same remote ID, including after lost responses. Invalidation or cancellation removes an already-synced event. A date with no time becomes an all-day event. A timed deadline becomes a one-minute marker. The API never adds attendees. [Calendar events](https://developers.google.com/workspace/calendar/api/v3/reference/events)
