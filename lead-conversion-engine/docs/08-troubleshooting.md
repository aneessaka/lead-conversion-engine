# Troubleshooting

Start every investigation in the same three places:
1. **ngrok inspector** http://localhost:4040: did GHL's webhook arrive? What was the body?
2. **n8n > Executions**: which node is red, and what does it say?
3. **Postgres**: `lce.events` (rejected / skipped and why), `lce.errors`, `lce.ai_decisions`.

| Symptom | Likely cause | Fix |
|---|---|---|
| Nothing reaches n8n | ngrok container down, wrong domain in the GHL webhook, PC asleep | `docker compose ps`; check the URL in the GHL workflow; open `https://YOUR-DOMAIN/healthz` |
| `lce.events` shows `rejected: bad or missing secret` | Custom value `LCE Webhook Secret` empty/old, or the webhook's custom data row `secret` is missing | Re-run onboarding (it rewrites the secret); check the `secret` row is `{{custom_values.lce_webhook_secret}}` |
| `rejected: unknown location_id` | Client not onboarded, or `location_id` custom data row missing | Run `onboard-client.ps1`; check the `location_id` row is `{{location.id}}` |
| `rejected: client status is paused` | Onboarding had a failed critical check | Run onboarding again and fix the `[FAIL]` lines |
| Onboarding: token check fails (401/403) | Token copied wrong, or from a different sub-account | Create a new Private Integration in **this** sub-account |
| Onboarding: custom fields missing | Field names/keys differ from the guide | Settings > Custom Fields: fix the unique keys (`contact.lce_...`) |
| GHL returns 422 "property ... should not exist" | GHL tightened validation on a payload field | Read the property name in the error. For custom fields, switch the value key: `UPDATE lce.settings SET value='fieldValue' WHERE key='ghl_cf_value_key';` (no code change) |
| GHL returns 400 "version not supported" | API version header changed | Update `ghl_version`, `ghl_version_conversations` or `ghl_version_calendars` in `lce.settings` (newest named version is `v3`) |
| AI never replies | WF03 not published, `lce-ai-paused` tag on the contact, contact DND, a staff member replied after the lead, or AI disabled for the client | Check `lce.events` for the skip reason |
| Chat widget / Messenger reply doesn't appear | The inbound message type wasn't recognised, so the reply went out on the default channel | Open the LCE-03 execution > **Pre-checks** output > `channel`. If it's wrong, the message type GHL used is in **GHL Get Messages** output (`messageType`); add it to `channelOf` in `build/build_workflows.py` and rebuild |
| AI replies twice | Two WF03-like workflows (e.g. an old copy) firing | Only one "Customer Replied" workflow should call n8n. Duplicate webhooks for the same message are already de-duplicated |
| AI replies but GHL Conversation AI also replies | GHL's built-in bot is on | Settings > Conversation AI: off |
| AI never books, always sends the link | Calendar `LCE Site Assessment` not found, has no availability, or no user assigned | Fix the calendar, re-run onboarding (check the calendar line) |
| Claude errors (401) | API key wrong or no credit | n8n > Credentials > LCE Anthropic > Test; add credit in the Anthropic console |
| Claude errors (400 about tool_choice) | Model changed to one that thinks by default | Use `claude-haiku-4-5-20251001` or `claude-sonnet-5` in `lce.clients.ai_model` / `lce.settings.default_model` |
| Reactivation contacts never get SMS | WF08 not published, contacts DND, or outside the WF08 time window | Check the contact's workflow history in GHL |
| Reactivation queue not moving | Outside the client's business hours, daily cap reached, or client paused | `SELECT status, count(*) FROM lce.dbr_queue GROUP BY 1;` use `release-dbr.ps1 -Force` to test |
| Webhook URLs changed | You changed ngrok domain or moved to a VPS | Search/replace the domain in the master's workflows, save a new snapshot, and update existing clients |

## Changing AI behaviour for one client

Almost everything is data, not code:

- Knowledge: edit `business_context` in the profile JSON and re-run onboarding.
- Stricter or looser handoff: `handoff_rules` and `qualification_rules.min_confidence`.
- Allow price ranges: put them in `business_context` and set `qualification_rules.allow_price_quotes` to `true`.
- Bigger model for a premium client: `"ai_model": "claude-sonnet-5"` in the profile.
- Switch the AI off completely (sequences keep running): `UPDATE lce.clients SET ai_enabled = false WHERE client_slug = '...';`
