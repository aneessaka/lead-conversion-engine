# GHL Build Guide: master template + snapshot

This is the part you build by hand in GoHighLevel, once. When it's done you save it as a **snapshot**, and every new client gets the whole system in one click.

Time needed the first time: about 3 to 4 hours. After that, a new client takes 20 to 30 minutes (see `04-client-onboarding-runbook.md`).

> GHL renames menu items from time to time. If a button name here doesn't match exactly, look for the closest one. The logic stays the same.

---

## 0. What you are building

| Piece | Count | Why it exists |
|---|---|---|
| Custom fields | 16 | Store enquiry details and everything the AI decides (score, tier, summary, handoff reason) |
| Custom values | 9 | Business name, agent name, booking link and so on. Templates use these, so no template is ever edited per client |
| Tags | 20 | Switches that start workflows and tell the AI what's going on |
| Pipeline | 1 (9 stages) | Where every lead sits |
| Calendar | 1 | The AI books straight into it |
| Form | 1 | Website enquiries |
| Workflows | 12 | Timing and delivery: SMS/email sequences, reminders, alerts, webhooks to n8n |
| Private Integration token | 1 per sub-account | Lets n8n read and write this sub-account |

**Rule of the architecture:** GHL does timing and delivery. n8n does thinking (AI) and integrations. So in GHL you'll only see simple, predictable workflows.

---

## 1. Start the GHL trial

1. Go to gohighlevel.com and start the free trial (14 days standard; some partner links give 30). A card is needed.
2. Pick the **Starter** plan for now (it allows 3 sub-accounts: 1 master + 2 demo clients). Upgrade only when you have paying clients.
3. In the agency view: **Settings > Company** set country Australia is not needed for you, but set your agency name.

## 2. Create the master sub-account

1. Agency view > **Sub-Accounts > Create Sub-Account > Blank**.
2. Name: `LCE Master Template`. Country: Australia. Time zone: `Australia/Sydney`.
3. Switch into the sub-account. Everything below happens inside it.
4. **Settings > Conversation AI** (or **AI Agents**): make sure the built-in bot is **OFF**. Our AI lives in n8n. Two bots would double-reply.

## 3. Custom fields (16)

**Settings > Custom Fields > Add Field**. Create a folder called `LCE` and put all of these in it.
The names must match exactly: n8n finds the fields by their key (`contact.lce_...`), and GHL builds the key from the name.

| # | Field name | Type | Key GHL will create |
|---|---|---|---|
| 1 | LCE Service Type | Single line | `contact.lce_service_type` |
| 2 | LCE Enquiry | Multi line | `contact.lce_enquiry` |
| 3 | LCE Timeframe | Single line | `contact.lce_timeframe` |
| 4 | LCE Property Type | Single line | `contact.lce_property_type` |
| 5 | LCE Budget | Single line | `contact.lce_budget` |
| 6 | LCE AI Score | Number | `contact.lce_ai_score` |
| 7 | LCE AI Tier | Single line | `contact.lce_ai_tier` |
| 8 | LCE AI Summary | Multi line | `contact.lce_ai_summary` |
| 9 | LCE AI Last Intent | Single line | `contact.lce_ai_last_intent` |
| 10 | LCE AI Last Reply At | Single line | `contact.lce_ai_last_reply_at` |
| 11 | LCE Handoff Reason | Single line | `contact.lce_handoff_reason` |
| 12 | LCE Source Detail | Single line | `contact.lce_source_detail` |
| 13 | LCE Last Service | Single line | `contact.lce_last_service` |
| 14 | LCE Last Job Date | Single line | `contact.lce_last_job_date` |
| 15 | LCE Quote Value | Single line | `contact.lce_quote_value` |
| 16 | LCE Campaign | Single line | `contact.lce_campaign` |

GHL shows the generated **unique key** when you create a field. Check it matches the right-hand column. If it doesn't (for example GHL adds a number because the name was used before), edit the key before saving. If a key is wrong, the onboarding check in n8n tells you exactly which one.

## 4. Custom values (9)

**Settings > Custom Values > Add**. Put a placeholder value in each (onboarding overwrites them per client).

| Name | Placeholder value | Merge field |
|---|---|---|
| LCE Business Name | Demo Business | `{{custom_values.lce_business_name}}` |
| LCE Agent Name | Sam | `{{custom_values.lce_agent_name}}` |
| LCE Owner Name | the team | `{{custom_values.lce_owner_name}}` |
| LCE Business Phone | (02) 5550 0000 | `{{custom_values.lce_business_phone}}` |
| LCE Booking Link | https://example.com/book | `{{custom_values.lce_booking_link}}` |
| LCE Review Link | https://example.com/review | `{{custom_values.lce_review_link}}` |
| LCE Service Area | Sydney metro | `{{custom_values.lce_service_area}}` |
| LCE DBR Topic | getting that job sorted | `{{custom_values.lce_dbr_topic}}` |
| LCE Webhook Secret | replace-me | `{{custom_values.lce_webhook_secret}}` |

The **Webhook Secret** is how n8n knows a webhook really came from this client's sub-account. Onboarding generates a unique one per client and writes it here automatically.

## 5. Tags (20)

**Contacts > Tags > Add Tag**. Creating them up front makes them selectable in workflow triggers.

| Tag | Set by | Meaning |
|---|---|---|
| `lce-new-lead` | n8n intake (LCE-01) | Starts WF01. Removed by WF01 straight away |
| `lce-stl` | WF01 | Went through speed-to-lead |
| `lce-src-missed-call` | WF10 | Came from a missed call |
| `lce-ai-hot` / `lce-ai-warm` / `lce-ai-cold` / `lce-ai-disq` | n8n (LCE-02) | AI qualification tier. `lce-ai-hot` starts the WF09 sales alert |
| `lce-handoff` | n8n (LCE-03) | A person must take over. Starts WF09 handoff alert |
| `lce-ai-paused` | n8n or staff | AI stays silent for this contact. Remove it to switch the AI back on |
| `lce-booked` | n8n / WF04 | Has an appointment |
| `lce-no-show` | WF05 | Missed the appointment |
| `lce-quote-sent` | WF06 | Quote sent |
| `lce-nurture` | n8n / sequences | Not now, check back later |
| `lce-not-interested` | n8n | Said no or wrong number. Never reactivated |
| `lce-opted-out` | n8n | Said STOP. Never messaged again |
| `lce-dbr` | n8n (LCE-05b) | Starts WF08 reactivation |
| `lce-dbr-replied` | n8n | Replied to reactivation |
| `lce-won` / `lce-lost` | WF11 | Final outcome |

## 6. Pipeline

**Opportunities > Pipelines > Create new pipeline**. Name: `LCE Lead Conversion`. Stages, in this order, exact names:

1. New Lead
2. Contacted
3. Engaged
4. Qualified
5. Booked
6. No-Show
7. Assessed
8. Quote Sent
9. Nurture

Won and Lost are opportunity **statuses** in GHL, not stages. The AI only ever moves a card **forward** (it will never undo a move a person made).

## 7. Calendar

**Calendars > Calendar Settings > New Calendar > Simple (or Round Robin if the client has several salespeople)**.

- Name: `LCE Site Assessment` (exact name, the AI books into this calendar)
- Duration 60 min, buffer 30 min, minimum scheduling notice 2 hours, date range 21 days.
- Availability: Mon-Fri 8:00-17:00, Sat 8:00-12:00 (each client changes it to match their real hours).
- Assign a team user so slots exist.
- Auto-confirm appointments: ON.
- Copy the calendar's booking link. That is the value for `LCE Booking Link` (for the demo clients, put it in their profile JSON).

## 8. Form and chat widget

**Sites > Forms > Builder > Add Form**: `LCE Enquiry Form`.

| Form element | Maps to |
|---|---|
| First Name | standard |
| Phone | standard |
| Email | standard |
| Suburb | standard City |
| Postcode | standard Postal Code |
| What do you need help with? | LCE Service Type |
| Tell us a bit about the job | LCE Enquiry |
| When are you hoping to get it done? | LCE Timeframe |
| Do you own or rent the property? | LCE Property Type |
| Consent checkbox (required) | text: `I agree to be contacted about my enquiry by phone, SMS and email. I can reply STOP at any time.` |

**Sites > Chat Widget**: create `LCE Chat`. You'll use it in the demo video: the AI replies to website chat messages exactly like SMS.

## 9. Private Integration token

**Settings > Private Integrations > Create new Integration**. Name: `LCE Engine`. Tick these scopes:

- contacts.readonly, contacts.write
- conversations.readonly, conversations.write
- conversations/message.readonly, conversations/message.write
- opportunities.readonly, opportunities.write
- calendars.readonly, calendars.write, calendars/events.readonly, calendars/events.write
- locations.readonly
- locations/customFields.readonly
- locations/customValues.readonly, locations/customValues.write
- users.readonly

Copy the token (it starts with `pit-`). **It is shown only once.** You'll paste it into the client's profile JSON. Tokens do not travel with snapshots, so every client sub-account gets its own.

---

## 10. Workflows (12)

**Automation > Workflows > Create Workflow > Start from scratch.** Put all of them in a folder `LCE`.

Every webhook to n8n uses the standard **Webhook** action (not the premium Custom Webhook), method POST, with these **Custom Data** rows:

| Key | Value |
|---|---|
| event | (see each workflow) |
| location_id | `{{location.id}}` |
| contact_id | `{{contact.id}}` |
| secret | `{{custom_values.lce_webhook_secret}}` |

`YOUR-DOMAIN` below is your ngrok domain (setup.ps1 prints the exact URLs). The URL is the same for every client. n8n tells clients apart by `location_id`.

After building each workflow: **Save**, then switch it to **Publish**.

### WF01 `LCE | WF01 Speed to Lead`
- **Triggers:** Form Submitted (form = LCE Enquiry Form) · Contact Tag added = `lce-new-lead` · (optional) Facebook Lead Form Submitted
- **Settings:** Allow re-entry OFF
- **Actions:**
  1. Remove Contact Tag `lce-new-lead`
  2. Add Contact Tag `lce-stl`
  3. Create/Update Opportunity: pipeline LCE Lead Conversion, stage **New Lead**, name `{{contact.name}}`, status Open. "Allow backward stage movement": OFF
  4. Send SMS: **STL-1** (templates in `ghl/message-templates.md`)
  5. Send Email: **STL-E1**
  6. Create/Update Opportunity: stage **Contacted**
  7. Webhook: `https://YOUR-DOMAIN/webhook/lce/new-lead`, custom data event = `new_lead` + the 3 standard rows
  8. Add to Workflow: `LCE | WF02 Persistent Follow-up`

Why this order: the SMS goes out in seconds even if n8n is down, and the stage is already Contacted before the AI moves it to Qualified (so GHL never moves it backwards).

### WF02 `LCE | WF02 Persistent Follow-up`
- **Trigger:** none (WF01 adds contacts to it)
- **Settings:** **Stop on response ON**, Allow re-entry OFF
- **Actions:** Wait 1 day → SMS **FU-1** → Wait 1 day → Email **FU-E2** → Wait 2 days → SMS **FU-3** → Wait 3 days → SMS **FU-4** → Wait 7 days → Email **FU-E5** → Wait 7 days → SMS **FU-6** → Wait 9 days → Create/Update Opportunity stage **Nurture** → Add tag `lce-nurture`

7 touches over 30 days, and it stops the moment the lead replies.

### WF03 `LCE | WF03 Inbound Reply → AI`
- **Trigger:** Customer Replied. Reply channel: leave empty (all channels). Filter: Contact Tag **does not include** `lce-ai-paused`
- **Settings:** **Allow re-entry ON** (every reply must fire)
- **Actions:**
  1. Remove from Workflow: WF02, WF05, WF06, WF08 (the lead is talking now, so the timed sequences stop)
  2. Webhook: `https://YOUR-DOMAIN/webhook/lce/inbound-reply`, custom data event = `inbound_reply`, plus `message_body` = `{{message.body}}`, plus the 3 standard rows

That's all. n8n reads the conversation, decides, and replies on the same channel.

### WF04 `LCE | WF04 Booking Confirmations & Reminders`
- **Triggers:** Customer Booked Appointment (calendar LCE Site Assessment) · Appointment Status = Confirmed (same calendar)
- **Settings:** Allow re-entry ON
- **Actions:**
  1. Remove from Workflow: WF02, WF05
  2. Add tag `lce-booked`, Remove tag `lce-no-show`
  3. Create/Update Opportunity stage **Booked**
  4. Send SMS **BK-1**, Send Email **BK-E1**
  5. Internal Notification (email + SMS to the assigned user / owner): `New booking: {{contact.name}} {{appointment.start_time}}`
  6. Wait until appointment time, 24 hours before → SMS **BK-2**
  7. Wait until appointment time, 2 hours before → SMS **BK-3**

### WF05 `LCE | WF05 No-Show Recovery`
- **Trigger:** Appointment Status = No Show (calendar LCE Site Assessment)
- **Settings:** Stop on response ON, Allow re-entry ON
- **Actions:** Add tag `lce-no-show` → Remove tag `lce-booked` → Opportunity stage **No-Show** → Wait 15 min → SMS **NS-1** → Wait 1 day → SMS **NS-2** → Wait 2 days → Email **NS-E1** → Wait 4 days → SMS **NS-3** → Wait 3 days → stage **Nurture** + tag `lce-nurture`

If they reply, WF03 hands it to the AI, which knows (from the tag) that this is a missed appointment and helps them rebook.

### WF06 `LCE | WF06 Quote Follow-up`
- **Trigger:** Pipeline Stage Changed: pipeline LCE Lead Conversion, stage **Quote Sent** (staff move the card when they send the quote)
- **Settings:** Stop on response ON, Allow re-entry ON
- **Actions:** Add tag `lce-quote-sent` → Wait 2 days → Webhook `https://YOUR-DOMAIN/webhook/lce/stalled-nudge` (event = `stalled`, `reason` = `quote_followup`, + 3 standard rows) → Wait 3 days → SMS **QF-2** → Wait 5 days → Email **QF-E3** → Wait 11 days → SMS **QF-4** → Wait 9 days → stage **Nurture** + tag `lce-nurture`

### WF07 `LCE | WF07 Stalled Opportunity Nudge`
- **Trigger:** Stale Opportunities: pipeline LCE Lead Conversion, stages **Engaged** and **Qualified**, stale for **2 days**
- **Settings:** Allow re-entry ON
- **Actions:** If/Else: contact tags include `lce-ai-paused` or `lce-opted-out` → End. Otherwise → Webhook `https://YOUR-DOMAIN/webhook/lce/stalled-nudge` (event = `stalled`, `reason` = `stale_engaged`, + 3 standard rows)

n8n writes one personal nudge from the actual conversation, and skips it if the lead has replied in the last 24 hours.

### WF08 `LCE | WF08 Database Reactivation`
- **Trigger:** Contact Tag added = `lce-dbr`. Filter: tags do not include `lce-opted-out`
- **Settings:** Stop on response ON, Allow re-entry OFF. **Time window** (in workflow settings): Mon-Sat 9:30am-6:00pm
- **Actions:** SMS **DBR-1** → Wait 2 days → SMS **DBR-2** → Wait 3 days → If/Else email is not empty → Email **DBR-E1** → Wait 5 days → SMS **DBR-3**

Contacts are fed in slowly by n8n (LCE-05b: small batches, business hours, daily cap), which protects the client's phone number from spam flags.

### WF09 `LCE | WF09 Hot Lead & Handoff Alerts`
- **Triggers:** Contact Tag added = `lce-ai-hot` · Contact Tag added = `lce-handoff`
- **Settings:** Allow re-entry ON
- **Actions:** If/Else "contact tags include `lce-handoff`":
  - Yes → Internal Notification SMS + email **HAND-1** → Assign to User (round robin or owner)
  - No → Internal Notification SMS + email **HOT-1**

n8n also creates a GHL task ("Call X - reason") and a note with the AI summary, so staff see everything on the contact.

### WF10 `LCE | WF10 Missed Call Text Back`
- **Trigger:** Call Status: incoming call, status No Answer / Voicemail / Busy (whatever your version lists for missed inbound calls)
- **Actions:** Wait 1 minute → SMS **MC-1** → Add tag `lce-src-missed-call` → Create/Update Opportunity stage **Contacted**

When they text back, WF03 hands the conversation to the AI.

### WF11 `LCE | WF11 Won / Lost`
- **Trigger:** Opportunity Status Changed (pipeline LCE Lead Conversion)
- **Settings:** Allow re-entry ON
- **Actions:** If/Else on status:
  - **Won** → Add tag `lce-won` → Remove from Workflow: WF02, WF05, WF06, WF08 → Webhook `https://YOUR-DOMAIN/webhook/lce/opportunity-won` (event = `opportunity_won` + 3 standard rows) → Wait 7 days → SMS **WON-1** (review request)
  - **Lost** → Add tag `lce-lost` → Remove from Workflow: WF02, WF05, WF06, WF08 → Wait 90 days → If/Else tags do not include `lce-opted-out` and do not include `lce-not-interested` → Remove tag `lce-dbr` → Add tag `lce-dbr` (the lead re-enters reactivation automatically)

### WF12 `LCE | WF12 Showed → Assessed`
- **Trigger:** Appointment Status = Showed (calendar LCE Site Assessment)
- **Actions:** Opportunity stage **Assessed** → Internal Notification to the assigned user: `Send the quote for {{contact.name}} and move the card to Quote Sent`

---

## 11. Test the master sub-account

Treat the master as client zero:

1. Make a profile file for it (copy `config/clients/sunpeak-solar.json`, set `location_id` and `ghl_token`, use `client_slug` `lce-master`).
2. Run `scripts\onboard-client.ps1 -ProfilePath <file>`. Every critical check must be `[OK]`. Fix what it reports and re-run.
3. Run the manual test script in `05-testing-qa.md` (web chat + email is enough).

## 12. Save the snapshot

Agency view > **Account Snapshots > Create New Snapshot**. Name `LCE v1.0`, source sub-account `LCE Master Template`.
When you improve something later, update the master first and save `LCE v1.1`.

## 13. Create the two demo clients

Agency view > **Sub-Accounts > Create Sub-Account**, choose snapshot `LCE v1.0`:

- `Sunpeak Solar & Batteries (Demo)`, time zone `Australia/Perth`
- `Harbourline Plumbing & Gas (Demo)`, time zone `Australia/Sydney`

Then follow `04-client-onboarding-runbook.md` for each one.

## Phone numbers and SMS: what's realistic

- **For a real Australian client:** buy an Australian number in the client's sub-account. GHL asks for a **Regulatory Bundle** (the client's Australian business details) before AU numbers work. Branded sender names must be registered on the ACMA SMS Sender ID Register (enforced since 1 July 2026). Budget a few days for this in every onboarding.
- **For your demo from Pakistan:** you don't need SMS. The AI handler is channel-agnostic, so the demo uses **web chat** and **email**, which work in the trial. The SMS path is the same code (it was tested in the automated suite).
