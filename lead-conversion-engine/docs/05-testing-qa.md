# Testing and QA

Three layers:

1. **Automated regression suite** (mock GHL + mock Claude, real n8n + Postgres): proves the plumbing, routing and guardrails. 60 checks.
2. **Manual end-to-end test** in a real GHL sub-account with real Claude: proves the channels and the AI's judgement.
3. **Ongoing QA** on live clients: SQL views over every AI decision.

---

## 1. Automated suite (developer machine, Linux/WSL/Mac)

```bash
python3 tests/e2e_run.py --n8n /path/to/node_modules/.bin/n8n
```

Needs n8n 2.40+ on Node 24 and a local Postgres (user `postgres`, password `pgtest`). It builds the database, imports and publishes all workflows into a fresh n8n, starts `tests/mock_server.py` (a strict fake of the GHL API v2 and the Anthropic Messages API), then runs these scenarios:

| Area | What is proven |
|---|---|
| Onboarding | discovers pipeline/stages/fields/calendar, saves config, writes secret + template custom values; half-built sub-account is saved as paused with the missing stage named; wrong token and wrong admin key rejected |
| Intake | field aliases mapped, AU phone normalised to +61, tags added; wrong key 401; no phone/email 400 |
| Qualification | score/tier/summary written, `lce-ai-hot` tag, card moved forward only, phone/email never sent to Claude |
| AI replies | reply, **real calendar booking**, price guardrail, forced handoff (note + task + pause), silence after handoff, STOP (no AI call, DND, lost), wrong number, not-now nurture, invented time rejected, low confidence to a person, email channel, 8-replies-per-24h limit |
| Safety | 3 duplicate webhooks = exactly 1 answer; wrong secret rejected; AI stays quiet if a person already answered |
| Multi-tenant | plumbing conversation uses only plumbing config |
| Nudges | quote follow-up sent; skipped when the lead replied in the last 24h |
| Reactivation | CSV cleaned (DNC, invalid, duplicates), re-upload does not double-queue, batch size and daily cap respected, admin key enforced, replies get reactivation context and an opportunity |
| Integrations | won job pushed to the client's job system |
| Errors | failing GHL call retried 3 times, then logged to `lce.errors` by LCE-99 |
| Config | switching `ghl_cf_value_key` works without code changes |

The last run's result is written to `tests/last_e2e_report.json`.

## 2. Manual test in GHL (per sub-account, 15 minutes)

Use your own email (and phone if the sub-account has SMS). Open the contact in GHL and the **Executions** list in n8n side by side.

| # | Do this | Expected |
|---|---|---|
| 1 | `scripts\send-test-lead.ps1 -Client <slug> -Index 0 -Email you@...` | Contact created, tags `lce-new-lead` (then removed) + `lce-src-...`; STL-1/STL-E1 sent within a minute; card in **Contacted** |
| 2 | Wait 10 seconds | LCE-02 execution green; contact has LCE AI Score / Tier / Summary; hot lead → WF09 alert arrives |
| 3 | Reply to the email (or chat widget): "Yes keen, we own the place" | LCE-03 green; AI answers on the same channel within ~25 s and offers 2 real times; card **Engaged** |
| 4 | Reply with one of the offered times | Appointment in `LCE Site Assessment`; card **Booked**; WF04 confirmation arrives |
| 5 | Ask "how much does it cost?" | Polite no-price answer, offers the visit |
| 6 | Ask something outside the business ("do you do pool heating?") | Says they don't / someone will confirm; no made-up facts |
| 7 | "Can someone call me?" | Holding reply; tags `lce-handoff` + `lce-ai-paused`; note + task on the contact; WF09 handoff alert |
| 8 | Send another message | No AI reply (paused). Remove `lce-ai-paused` and `lce-handoff` to switch it back on |
| 9 | New test contact, reply "STOP" | No reply, contact DND, tag `lce-opted-out` |
| 10 | Move a card to **Quote Sent**, wait (or temporarily set WF06 wait to 1 minute) | Personal AI nudge referencing the enquiry |
| 11 | Upload 5 test rows with your own email via `upload-dbr.ps1`, then `release-dbr.ps1 -Force` | Contacts appear with `lce-dbr`; DBR-1 arrives; replying gets a reactivation-aware answer |
| 12 | Mark an opportunity **Won** | LCE-07 logs `skipped` (no outbound URL) or pushes to the job system |

Real-AI checks to watch in steps 3-7: short replies, one question at a time, no repeated questions, no invented times or prices, honest if asked "are you a bot?".

## 3. QA on live clients (SQL)

Open the database: `docker compose exec postgres psql -U lce -d lce`

Last 20 AI decisions for a client:
```sql
SELECT created_at, contact_id, inbound_text, intent, action, guardrail, reply_text
FROM lce.ai_decisions d JOIN lce.clients c USING (location_id)
WHERE c.client_slug = 'sunpeak-solar' AND kind = 'reply'
ORDER BY created_at DESC LIMIT 20;
```

Where the guardrails had to step in (review these weekly, they show what to add to `business_context`):
```sql
SELECT guardrail, count(*), max(created_at) AS last_seen
FROM lce.ai_decisions WHERE guardrail IS NOT NULL AND created_at > now() - interval '7 days'
GROUP BY guardrail ORDER BY 2 DESC;
```

Daily numbers per client (qualified, AI replies, AI bookings, handoffs, token usage):
```sql
SELECT * FROM lce.v_daily_summary ORDER BY day DESC, client_slug LIMIT 30;
```

Errors:
```sql
SELECT created_at, workflow_name, node_name, message, execution_url FROM lce.errors ORDER BY id DESC LIMIT 20;
```

Rejected or skipped webhooks (bad secret, paused client, AI paused...):
```sql
SELECT created_at, workflow, status, detail FROM lce.events WHERE status <> 'ok' ORDER BY id DESC LIMIT 20;
```

Set `alert_webhook_url` to a Slack/Discord/Teams incoming-webhook URL so errors reach you instantly:
```sql
UPDATE lce.settings SET value = 'https://hooks.slack.com/services/...' WHERE key = 'alert_webhook_url';
```
