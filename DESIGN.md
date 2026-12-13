# Folio design system: Ink & paper

Folio is a private reading and working tool for one student: today's tasks, the daily digest, and a search across class WhatsApp groups. The mode is **Operate**, with Digests in **Read**.

Brief, in Teja's words: "more classy simple, sleek... with its own aesthetic". The look is pinned: off-white paper, near-black ink, one deep green.

## Tokens (`app/static/style.css`)
| Token | Day | Night |
|---|---|---|
| paper | `#f6f4ee` | `#131514` |
| ink / ink-2 / ink-3 | `#1b1c1a` / `#4f4e49` / `#6b6a63` | `#e8e5dc` and matching |
| rule / rule-strong | `#dcd8cd` / `#b9b4a6` | matching |
| accent | `#183b32` (deep green) | `#9cc9b3` |
| danger | `#9a2f1f` | `#ec9b8a` |

The detector's "cream palette" warning is accepted: the paper colour is part of the brief.

## Type
- Headings: **Source Serif 4**. Body: **Public Sans**.
- Both self-hosted as woff2, latin and latin-ext.
- Base 1rem. Page title 2.5rem (2rem on phones). Meta text 0.875rem.

## Theme
- `theme.js` sets day or night from Hyderabad sunrise and sunset. It runs before first paint and re-checks every few minutes.
- `?theme=day|night` forces a theme.
- There is no manual toggle.

## Layout
- A top bar with the five sections.
- On phones (≤720px) the sections move to a bottom tab bar with line icons.
- Content column: 46rem max, 60rem on Tasks.
- Sections are separated by hairline rules. There are no cards, shadows or tiles.
- Tasks: a date column (day, with the time on a second line), then title and meta. Tap a task to open its edit form.

## Rules
- No emoji or glyph icons, no eyebrow labels, no side stripes, no gradients, no glass.
- There is one accent, used for primary buttons, the active tab, focus rings and links.
- Red is used only for late items and destructive actions.
- Motion is limited to short fades. It is turned off under `prefers-reduced-motion`.
- CSP is `default-src 'self'`: no inline scripts or styles.

## Review shots
`.impeccable/review/` contains the shots from each stage. Stages: `3-build` (first build), `4-polish` (final), plus `desktop.png` and `mobile.png`.
