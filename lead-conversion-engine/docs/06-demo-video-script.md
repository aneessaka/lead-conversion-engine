# Demo video script (4:30, Loom or OBS)

Loom's free plan stops at 5 minutes, so this is written for 4:30. Speak slowly, in your own words. The lines below are a guide, not something to read word for word.

## Prepare before you hit record (30 min)

- [ ] Both demo sub-accounts onboarded (`onboard-client.ps1` all `[OK]`).
- [ ] Speed up the AI for recording: `UPDATE lce.settings SET value = '5' WHERE key = 'reply_debounce_seconds';` (set it back to `20` after).
- [ ] Sunpeak chat widget on a simple GHL funnel page (Sites > Funnels > one blank page > add the chat widget). Open it in an **incognito** window.
- [ ] Browser tabs, in this order:
  1. `proposal/architecture.png`
  2. GHL Sunpeak sub-account: **Contacts**
  3. GHL Sunpeak: **Opportunities** (LCE Lead Conversion board)
  4. GHL Sunpeak: **Calendars**
  5. n8n: **Executions** list
  6. Incognito window with the chat widget page
  7. GHL Harbourline sub-account: **Conversations**
- [ ] PowerShell open in the kit folder, font size 16+, commands typed and ready (press ↑ to recall).
- [ ] Hide secrets: never show `docker\.env`, the n8n credential screens, or a `pit-` token. Close the ngrok inspector.
- [ ] Browser zoom 110-125% so text is readable. Notifications off.
- [ ] Do one full dry run. Delete the dry-run contacts afterwards.

## Script

### 0:00 - 0:20 · Hook
**Screen:** architecture diagram.
> "Hi, I'm Anees. For your lead-conversion service I built a working version of the delivery infrastructure: GoHighLevel plus n8n plus Claude. Two Australian demo clients, one reusable engine. Let me show you it running."

### 0:20 - 0:50 · How it's built
**Screen:** architecture diagram, point with the cursor.
> "GHL does timing and delivery: the SMS and email sequences, calendar, pipeline, reminders. n8n is the brain: AI qualification, reply handling, booking, handoffs and integrations. Each client is one row of config in Postgres, so the same workflows serve every client. Nothing is copied per client."

### 0:50 - 1:40 · Speed-to-lead + AI qualification
**Screen:** PowerShell → run
`scripts\send-test-lead.ps1 -Client sunpeak-solar -Index 0 -Email <your email>`
then GHL Contacts → open the new contact.
> "A lead comes in from a Facebook ad. Within seconds GHL sends the first SMS and email, and n8n asks Claude to qualify it."

Show on the contact: **LCE AI Score**, **Tier = hot**, **Summary**. Switch to Opportunities: card in **Qualified**. Show the hot-lead alert email if you have it.
> "Score, tier and a two-line summary for the salesperson. Hot leads trigger an instant alert. The AI never sees the phone number or email, only what it needs."

### 1:40 - 2:50 · AI conversation and booking
**Screen:** incognito chat widget.
Type: `Hi, we're keen on a battery for our place in Baldivis. We own it.`
> "Now the lead replies. It doesn't matter if it's SMS, email or web chat, it's the same engine."

Wait for the reply (it offers two real times from the calendar). Type one of them, e.g. `Thursday 9am works`.
Switch to Calendars → show the new appointment. Switch to Opportunities → card in **Booked**.
> "It offered real free slots from the GHL calendar, and when I picked one it booked it and moved the deal to Booked. The AI can only book a time it actually offered. That's checked in code, not left to the model."

Back in chat: `How much would it cost?`
> "Pricing: the client doesn't want prices by text, so the AI explains and steers back to the visit. Guardrails like this are code rules: no prices, no invented times, low confidence goes to a human."

### 2:50 - 3:20 · Human handoff
Type: `Can someone just call me?`
Show the contact: tags `lce-handoff` + `lce-ai-paused`, the note with the AI summary, and the task "Call ... ".
> "When someone asks for a person, complains, or it's an emergency, the AI hands off: the sales team gets an alert, a task and a summary, and the AI goes quiet so it never talks over a human."

### 3:20 - 3:50 · Second client, same engine
**Screen:** Harbourline sub-account. Show a conversation where you sent `I can smell gas near the heater` (do this just before recording).
> "This is a different client, a Sydney plumber. Same workflows, different config. For a gas smell it gives the safety step and the office number, then hands off. It only uses this client's knowledge, never the solar client's."

### 3:50 - 4:15 · Database reactivation
**Screen:** PowerShell → run `scripts\upload-dbr.ps1 -Client sunpeak-solar -Csv .\data\dbr_sunpeak_solar.csv -Batch demo`
> "Reactivation: I upload an old customer list. It cleans phone numbers, drops do-not-contact rows and duplicates, then releases small batches during business hours with a daily cap, so the client's number doesn't get flagged. Replies go to the same AI, which knows it's a reactivation conversation."

### 4:15 - 4:35 · Onboarding a new client
**Screen:** PowerShell → run `scripts\onboard-client.ps1 -ProfilePath .\config\clients\harbourline-plumbing.json` and let the green checklist show.
> "New client: load the snapshot, add a token and a profile, run this. It finds every pipeline stage, field and calendar, sets the secrets and tells you exactly what's missing. About 30 minutes per client. There's also a 60-check automated test suite and full docs."

### 4:35 - 4:45 · Close
> "Happy to walk you through the code or adapt it to your stack. Thanks for watching."

## After recording

- [ ] Set `reply_debounce_seconds` back to `20`.
- [ ] Trim the start and end in Loom. Title: `GHL + n8n lead conversion engine - working demo`.
- [ ] Share link with "anyone with the link can view". Paste it into the proposal.
