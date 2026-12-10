# LCE message templates (GHL workflows)

All copy is written once in the **master template sub-account** and travels to every client through the snapshot.
Client-specific words come from **custom values**, so you never edit a template per client.

Merge fields used:

| Merge field | Comes from |
|---|---|
| `{{contact.first_name}}`, `{{contact.city}}` | Contact |
| `{{contact.lce_service_type}}` | LCE custom field (filled by form, intake API or the AI) |
| `{{custom_values.lce_business_name}}` | Custom value, filled by onboarding |
| `{{custom_values.lce_agent_name}}` | Custom value (the AI assistant's first name, e.g. Mia) |
| `{{custom_values.lce_owner_name}}` | Custom value |
| `{{custom_values.lce_business_phone}}` | Custom value |
| `{{custom_values.lce_booking_link}}` | Custom value |
| `{{custom_values.lce_review_link}}` | Custom value |
| `{{custom_values.lce_dbr_topic}}` | Custom value, e.g. "adding a battery to your place" |
| `{{appointment.start_time}}` | Appointment (pick it from the merge-field menu in the SMS box) |

Rules followed in every message (Australian Spam Act 2003):

- The business is named in every marketing message.
- Every automated sequence message has a free opt-out: `Txt STOP to opt out`. GHL handles STOP automatically for SMS (sets DND).
- No prices, no fake urgency, no discounts. Short, plain Australian English.
- Reactivation (WF08) goes only to past customers or past enquirers the client has a real relationship with. The client confirms this in writing before the first upload.

If a template has no `{{contact.lce_service_type}}` value, GHL prints nothing. Every template below still reads correctly when that field is empty ("your enquiry" is used as the fallback wording where needed).

---

## WF01 Speed to Lead

**STL-1 SMS (instant)**
```
Hi {{contact.first_name}}, it's {{custom_values.lce_agent_name}} from {{custom_values.lce_business_name}}. Thanks for your enquiry. Quick one so we can help: is this for your own home, and what suburb are you in? Txt STOP to opt out
```

**STL-E1 Email (instant)**
Subject: `Your enquiry with {{custom_values.lce_business_name}}`
```
Hi {{contact.first_name}},

Thanks for getting in touch with {{custom_values.lce_business_name}}. I'm {{custom_values.lce_agent_name}}, and I'll help you get this sorted.

The easiest next step is a quick visit so we can look at the job properly and give you a written quote. You can pick a time here:
{{custom_values.lce_booking_link}}

Or just reply to this email with any questions.

Cheers,
{{custom_values.lce_agent_name}}
{{custom_values.lce_business_name}} | {{custom_values.lce_business_phone}}
```

## WF02 Persistent Follow-up (stops on reply)

**FU-1 SMS (+1 day, 10:00am)**
```
Hi {{contact.first_name}}, {{custom_values.lce_agent_name}} again from {{custom_values.lce_business_name}}. Still keen to get your enquiry sorted? You can grab a time here: {{custom_values.lce_booking_link}} Txt STOP to opt out
```

**FU-E2 Email (+2 days)**
Subject: `What happens at the visit`
```
Hi {{contact.first_name}},

In case it helps, here's how it works with {{custom_values.lce_business_name}}:

1. We visit at a time that suits you.
2. We look at the job and answer your questions on the spot.
3. You get a written quote. No pressure, no obligation.

Book a time here: {{custom_values.lce_booking_link}}
Or reply to this email and I'll help.

{{custom_values.lce_agent_name}}
```

**FU-3 SMS (+4 days)**
```
Hi {{contact.first_name}}, did you get a chance to look at times? Happy to answer any questions by text too. - {{custom_values.lce_agent_name}}, {{custom_values.lce_business_name}}. Txt STOP to opt out
```

**FU-4 SMS (+7 days)**
```
Hi {{contact.first_name}}, is this still on your list, or has it been sorted already? Either answer is totally fine. - {{custom_values.lce_business_name}}. Txt STOP to opt out
```

**FU-E5 Email (+14 days)**
Subject: `Should I keep your enquiry open?`
```
Hi {{contact.first_name}},

I haven't heard back, so I just wanted to check if you'd like us to keep your enquiry open.

If the timing isn't right, no worries at all. Just reply "later" and I'll check back in a few months.

{{custom_values.lce_agent_name}}
{{custom_values.lce_business_name}}
```

**FU-6 SMS (+21 days, break-up)**
```
Hi {{contact.first_name}}, I'll close off your enquiry for now so we stop messaging. If you want to pick it up later, just reply here. - {{custom_values.lce_agent_name}}, {{custom_values.lce_business_name}}
```

## WF04 Booking Confirmations & Reminders

**BK-1 SMS (instant)**
```
You're booked in, {{contact.first_name}}: {{appointment.start_time}} with {{custom_values.lce_business_name}}. Need to change it? Just reply here.
```

**BK-E1 Email (instant)**
Subject: `Booked: {{appointment.start_time}}`
```
Hi {{contact.first_name}},

You're booked in with {{custom_values.lce_business_name}} for {{appointment.start_time}}.

To make the visit quick and useful, please have any recent bills or photos of the job handy.
Need to change the time? Reply to this email or call {{custom_values.lce_business_phone}}.

See you then,
{{custom_values.lce_agent_name}}
```

**BK-2 SMS (24 hours before)**
```
Hi {{contact.first_name}}, reminder: {{custom_values.lce_business_name}} is booked for {{appointment.start_time}}. Reply YES to confirm or let us know if you need a new time.
```

**BK-3 SMS (2 hours before)**
```
Hi {{contact.first_name}}, see you soon ({{appointment.start_time}}). If anything's changed, reply here or call {{custom_values.lce_business_phone}}.
```

## WF05 No-Show Recovery (stops on reply)

**NS-1 SMS (+15 minutes)**
```
Hi {{contact.first_name}}, sorry we missed you today. No stress at all. Want to pick a new time? {{custom_values.lce_booking_link}}
```

**NS-2 SMS (+1 day)**
```
Hi {{contact.first_name}}, just checking you saw my last message. Happy to find a time that works better for you. - {{custom_values.lce_business_name}}. Txt STOP to opt out
```

**NS-E1 Email (+3 days)**
Subject: `Let's find a better time`
```
Hi {{contact.first_name}},

We missed each other for your appointment. Life gets busy, it happens.
If you'd still like us to take a look, pick any time that suits here: {{custom_values.lce_booking_link}}

{{custom_values.lce_agent_name}}, {{custom_values.lce_business_name}}
```

**NS-3 SMS (+7 days)**
```
Hi {{contact.first_name}}, last one from me. If you want to rebook later, just reply here any time. - {{custom_values.lce_business_name}}
```

## WF06 Quote Follow-up (stops on reply)

Day 2: **AI nudge** (n8n LCE-04 writes a personal message from the quote and conversation).

**QF-2 SMS (+5 days)**
```
Hi {{contact.first_name}}, just checking the quote came through OK. Any questions I can pass on to {{custom_values.lce_owner_name}}? - {{custom_values.lce_business_name}}. Txt STOP to opt out
```

**QF-E3 Email (+10 days)**
Subject: `Any questions about your quote?`
```
Hi {{contact.first_name}},

Just following up on the quote from {{custom_values.lce_business_name}}.
If anything in it isn't clear, or you'd like to change something, reply to this email and {{custom_values.lce_owner_name}} will sort it out.

{{custom_values.lce_agent_name}}
```

**QF-4 SMS (+21 days, break-up)**
```
Hi {{contact.first_name}}, I'll close the quote off on our side for now. If you'd like to go ahead later, just reply here and we'll pick it straight back up. - {{custom_values.lce_business_name}}
```

## WF08 Database Reactivation (stops on reply)

**DBR-1 SMS (instant, when the contact is released by LCE-05b)**
```
Hi {{contact.first_name}}, it's {{custom_values.lce_agent_name}} from {{custom_values.lce_business_name}}. We helped you a while back. Are you still thinking about {{custom_values.lce_dbr_topic}}? Txt STOP to opt out
```

**DBR-2 SMS (+2 days)**
```
Hi {{contact.first_name}}, just bumping this up in case it got buried. Worth a quick chat about {{custom_values.lce_dbr_topic}}? - {{custom_values.lce_business_name}}. Txt STOP to opt out
```

**DBR-E1 Email (+5 days)**
Subject: `Quick question, {{contact.first_name}}`
```
Hi {{contact.first_name}},

It's {{custom_values.lce_agent_name}} from {{custom_values.lce_business_name}}. Are you still thinking about {{custom_values.lce_dbr_topic}}?

Just reply yes or no. Either way is fine.

{{custom_values.lce_agent_name}}
```

**DBR-3 SMS (+10 days, final)**
```
Hi {{contact.first_name}}, last message from me on this. If you ever want us to take a look, just reply here. - {{custom_values.lce_business_name}}
```

## WF09 Internal alerts (to staff, not the lead)

**HOT-1 internal SMS / email**
```
HOT LEAD: {{contact.name}} {{contact.phone}} ({{contact.city}}). Score {{contact.lce_ai_score}}. {{contact.lce_ai_summary}} Call within 5 minutes.
```

**HAND-1 internal SMS / email**
```
AI HANDOFF: {{contact.name}} {{contact.phone}}. Reason: {{contact.lce_handoff_reason}}. {{contact.lce_ai_summary}} The AI is paused for this contact. Please call now.
```

## WF10 Missed Call Text Back

**MC-1 SMS (instant)**
```
Hi, it's {{custom_values.lce_business_name}}. Sorry we missed your call. What can we help you with? Reply here and we'll get straight back to you. Txt STOP to opt out
```

## WF11 Won / Lost

**WON-1 SMS (+7 days after Won)**
```
Hi {{contact.first_name}}, thanks for choosing {{custom_values.lce_business_name}}. If you're happy with the job, a quick review would mean a lot to our small team: {{custom_values.lce_review_link}}
```
