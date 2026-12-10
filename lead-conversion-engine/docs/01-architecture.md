# Architecture

## Design goals (from the brief)

1. Reusable, not one-off: one set of workflows serves every client.
2. Configured quickly when a new client is onboarded.
3. Modular: each capability can be switched on, off or changed on its own.
4. Safe: the AI never talks over a human, never spams, never invents facts.
5. Easy to troubleshoot and document.

## The split

| Layer | Responsible for | Why here |
|---|---|---|
| **GoHighLevel** (one sub-account per client, all from one snapshot) | Contacts, pipeline, calendar, SMS/email/chat delivery, timed sequences, reminders, staff alerts | GHL is best at timing and delivery, and agencies already know it. Sequences keep working even if n8n is down |
| **n8n** (one instance, multi-tenant) | AI qualification, AI replies, booking, handoff, nudges, reactivation pacing, onboarding, integrations, error handling | Logic that needs code, AI, state or external APIs |
| **Postgres `lce` database** | Client registry (config + IDs + token), audit log, AI decision log, idempotency, reactivation queue, errors | Makes "a new client" a row of data instead of a copy of workflows |
| **Claude** (Haiku 4.5 by default) | Judgement: scoring, understanding replies, writing messages | Called with forced tool calls so the output is structured JSON, then checked by code |

## How a message flows

```
Lead replies (SMS / email / web chat / FB / IG / WhatsApp)
  → GHL WF03 "Customer Replied" → stops timed sequences → Webhook (location_id, contact_id, secret)
  → n8n LCE-03
      gate: client exists, active, secret matches, AI enabled
      debounce 20s (a burst of texts gets one answer)
      read contact + full conversation from GHL API
      skip if: DND, opted out, AI paused, a person already answered
      claim the message id in Postgres (duplicate webhooks do nothing)
      STOP keywords → opt-out without calling AI
      8+ AI replies in 24h → hand to a person without calling AI
      fetch real free calendar slots
      Claude decide_next_step (intent, confidence, action, reply, slot, extracted facts, summary)
      code guardrails (see below)
      book appointment if a real offered slot was accepted
      reply on the same channel → update fields → tags → move stage forward → handoff note + task
      log the decision
```

## Modules

| Brief item | GHL | n8n |
|---|---|---|
| Speed-to-lead | WF01 (instant SMS + email, opportunity), WF10 missed-call text back | LCE-01 intake API for any external source |
| AI qualification | | LCE-02 (score, tier, summary, forward stage move) |
| AI response handling / conversion | WF03 (reply → webhook) | LCE-03 |
| Persistent SMS/email follow-up | WF02 (7 touches / 30 days, stops on reply) | |
| Quote / stalled follow-up | WF06 (quote sequence), WF07 (stale opportunities) | LCE-04 personal AI nudge |
| Booking, reminders, no-show | WF04, WF05, WF12 | LCE-03 books into the calendar |
| Pipeline management | stage moves in every WF | forward-only stage moves from AI outcomes |
| Human handoff + sales notifications | WF09 (hot lead + handoff alerts) | LCE-03 (pause AI, note, task) |
| Database reactivation | WF08 (sequence) + WF11 (lost → reactivate after 90 days) | LCE-05a upload/clean, LCE-05b paced release |
| CRM / calendar / webhook / API integrations | | LCE-01 inbound, LCE-07 won jobs → job system, GHL API v2 throughout |
| Onboarding | snapshot | LCE-06 discovers IDs, saves config, writes secrets and custom values |
| Monitoring | | LCE-99 error workflow → `lce.errors` + Slack/Discord alert |

## Multi-tenancy

- Every GHL webhook carries `location_id` and the client's `secret` (a GHL custom value set by onboarding).
- n8n loads that client's row from `lce.clients`: token, time zone, stage IDs, field IDs, calendar, business knowledge, rules.
- Pipeline stage IDs and custom field IDs differ in every sub-account. Onboarding discovers them by name and stores maps, so workflows never contain hard-coded IDs.
- A client's prompt only ever contains that client's knowledge (tested).

## AI guardrails (code, not prompt)

| Rule | Behaviour |
|---|---|
| Complaint, emergency, asks for a person | Forced handoff even if the model chose to reply |
| Confidence below `min_confidence` (0.55 default) | Handoff with a holding message |
| Booking | Only a slot that was actually offered (matched by time); otherwise a polite alternative |
| Prices | Any dollar figure is replaced with a no-price answer unless the client allows price ranges |
| STOP / unsubscribe | No AI call, no reply, DND on, opportunity lost |
| Length | 320 characters for SMS/chat, 1,200 for email, cut at a sentence end |
| Long conversations | After 8 AI replies in 24h, a person takes over |
| Data minimisation | Phone and email are never sent to Claude |
| Forward-only pipeline | The AI never moves a card backwards past a person's move |

## Security

- Admin endpoints (onboarding, reactivation upload/release) need `x-lce-admin-key`, generated at install.
- Client webhooks need the client's secret. Wrong secret → rejected and logged.
- Claude and Postgres credentials live in n8n's encrypted credential store. The setup script deletes the temporary credential file straight away.
- Private Integration tokens are stored in the `lce` database (needed to call each sub-account). Keep the VPS/database private, rotate tokens every 90 days (re-run onboarding with the new token).
- n8n keeps 14 days of execution history (`EXECUTIONS_DATA_MAX_AGE`).

## Compliance (Australia)

- Spam Act 2003: every sequence message names the business and includes a free opt-out. STOP is honoured instantly.
- Reactivation only for the client's own past customers / enquirers, confirmed in writing, released slowly.
- Branded SMS sender IDs must be on the ACMA SMS Sender ID Register (from 1 July 2026).
- The AI says it's a virtual assistant if asked.

## Scaling notes

- GHL API limits are per sub-account (100 requests / 10 s burst, 200k/day), so adding clients doesn't share one budget. Reactivation release uses small batches with 1 s gaps.
- One n8n instance on a 2 vCPU / 4 GB VPS handles dozens of clients at typical volumes. For much more, run n8n in queue mode with workers (same workflows).
- Everything the engine does is logged per client, so per-client reporting and billing are simple SQL.

## Configuration reference

`lce.settings` (global): API base URLs, API version headers, custom field value key, default model, debounce, AI reply limit, alert webhook, admin key.

`lce.clients` (per client, written by onboarding from `config/clients/<slug>.json`): identity and time zone, token and secret, AI on/off, model, agent/owner names, phone, booking and review links, service area, hours, `business_context`, `qualification_rules` (ideal lead, hot signals, disqualifiers, required info, min confidence, prices allowed, booking noun), `handoff_rules`, discovered pipeline/stage/field/calendar IDs, reactivation batch size and daily cap, outbound webhook for won jobs.
