# Client onboarding runbook (20-30 minutes per client)

This is the repeatable part, the reason the system is sellable. Nothing here is custom code.

## Before you start: collect from the client

Send them this list (the answers go straight into the profile JSON):

1. Business name, trading suburb/city, time zone.
2. What the AI assistant should be called (a first name, e.g. "Mia").
3. Owner or sales lead's first name, office phone number.
4. Services they do, and the ones they **don't** do.
5. Service area (suburbs or regions), and anywhere they won't go.
6. Business hours.
7. How their sales process works (free visit? phone quote? call-out fee?), and what happens after the visit.
8. Pricing policy (default: the AI never quotes prices).
9. Their top 5 to 10 FAQs with the answers.
10. What always needs a human (complaints, insurance, strata, emergencies...).
11. Who gets hot-lead and handoff alerts (name, mobile, email).
12. Their old customer / old lead list for reactivation (CSV), plus written confirmation that these people are past customers or enquirers.
13. Their booking calendar hours, and whether they already use a job-management tool (ServiceM8, Tradify, simPRO...) that won jobs should be pushed into.

## Step 1. Create the sub-account from the snapshot (5 min)

1. Agency view > **Sub-Accounts > Create Sub-Account** > choose snapshot `LCE v1.x`.
2. Fill the business details. Time zone must be the client's (e.g. `Australia/Perth`).
3. Open the sub-account > **Automation > Workflows** > folder `LCE`. Snapshot workflows usually arrive as **Draft**: open each of the 12 and **Publish**.
4. **Settings > Conversation AI**: make sure the GHL bot is off.

## Step 2. Channels (time depends on the client)

- **Email:** Settings > Email Services. Use LC Email with the client's own sending domain for real volume.
- **SMS (Australia):** Settings > Phone Numbers > buy an Australian number. Complete the **Regulatory Bundle** with the client's business details. If they want a branded sender name, it must be registered on the ACMA SMS Sender ID Register. Allow a few days.
- **Chat widget:** Sites > Chat Widget > `LCE Chat` > put the install code on their website.
- **Calendar:** Calendars > `LCE Site Assessment` > set their real hours and assign their team.
- **Missed calls:** if they forward their business number to the GHL number, WF10 texts back missed calls.

## Step 3. Private Integration token (2 min)

Sub-account > **Settings > Private Integrations > Create** > name `LCE Engine` > tick the scopes listed in `03-ghl-build-guide.md` section 9 > copy the `pit-...` token.

## Step 4. Write the profile JSON (10 min)

1. Copy `config/clients/sunpeak-solar.json` to `config/clients/<client-slug>.json`.
2. Fill:
   - `location_id`: Sub-account > Settings > Business Profile (the "Location ID"), or from the URL `.../location/<THIS>/...`
   - `ghl_token`: from Step 3
   - `client_slug`: lowercase with dashes, e.g. `coastal-roofing-gc`
   - everything else from the client's answers. `business_context` is the most important field: it is the only knowledge the AI is allowed to use.
   - `handoff_user_email`: the GHL user who should get handoff tasks (optional)
   - `outbound_webhook_url`: their job system's webhook for won jobs (optional)

Tip: write `business_context` the way you'd brief a new receptionist: SERVICES, WE DO NOT DO, HOW WE SELL, PRICING POLICY, FAQ.

## Step 5. Run onboarding (1 min)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\onboard-client.ps1 -ProfilePath .\config\clients\<client-slug>.json
```

It checks the token, finds the pipeline, 9 stages, 16 custom fields, calendar and custom values, saves the client, generates a unique webhook secret and writes it (and the business name, agent name, booking link and so on) into the sub-account's custom values.

Every critical line must say `[OK]`. If something fails, fix it in GHL and run the same command again. It's safe to re-run.

## Step 6. Test before go-live (10 min)

Run the test script in `05-testing-qa.md` against this sub-account with your own phone/email. Minimum:

- [ ] Test lead in via `send-test-lead.ps1` → speed-to-lead SMS/email arrives within a minute
- [ ] Contact shows LCE AI Score, Tier and Summary; opportunity is in Contacted or Qualified
- [ ] Reply "yes interested" → AI answers on the same channel and offers real calendar times
- [ ] Accept a time → appointment appears in the calendar, card moves to Booked, confirmation arrives
- [ ] Ask "can someone call me" → handoff alert reaches the client's phone/email, AI goes quiet
- [ ] Reply STOP → no reply, contact is DND

## Step 7. Go live

- [ ] Point their lead sources at GHL: website form (embed LCE Enquiry Form) or send existing forms / Facebook / Google leads to `https://YOUR-DOMAIN/webhook/lce/intake` with header `x-lce-key` = the client's webhook secret.
- [ ] Reactivation: upload their list, then let the schedule release it (see below).
- [ ] Tell the client: staff can take over any conversation by adding tag `lce-ai-paused` (the AI also pauses itself on handoff), and remove it to switch the AI back on.
- [ ] Book a 15-minute check-in for day 3 to review the first real AI conversations (`05-testing-qa.md` has the SQL).

### Reactivation upload

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\upload-dbr.ps1 -Client <client-slug> -Csv .\path\to\list.csv -Batch spring-2026
```

Required columns: `first_name`, `phone` and/or `email`. Useful extras: `last_name`, `suburb`, `postcode`, `last_service`, `last_job_date`, `quote_value`, `notes`, `status`. Rows marked DNC / unsubscribed / opted out are skipped automatically.

The queue is released every 30 minutes during the client's business hours (Mon-Fri 9:30-17:00, Sat 10:00-13:00 their time), `dbr_batch_size` per run, never more than `dbr_daily_cap` per day. To push a batch right now (demos): `scripts\release-dbr.ps1 -Client <client-slug> -Force`.

## Offboarding / pausing a client

```sql
UPDATE lce.clients SET status = 'paused' WHERE client_slug = '<client-slug>';
```

Every webhook from that sub-account is then rejected and logged. Set it back to `active` to resume.
