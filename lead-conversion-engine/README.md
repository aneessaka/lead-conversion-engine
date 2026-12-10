# Lead Conversion Engine (LCE)

Reusable lead-conversion infrastructure for service businesses: **GoHighLevel + n8n + Claude + Postgres**.
One GHL snapshot and one multi-tenant n8n engine serve every client. A new client is a sub-account from the snapshot plus one profile file.

**Modules:** speed-to-lead · AI qualification · AI reply handling and booking · persistent SMS/email follow-up · quote and stalled-opportunity nudges · booking reminders and no-show recovery · pipeline automation · human handoff and sales alerts · database reactivation · CRM/job-system integration · one-command client onboarding · error monitoring.

Status: engine built and tested against a strict mock of the GHL API v2 and Claude API (**60/60 automated checks**). Demo clients are fictional.

## Folder map

```
START-HERE.md              the order to do everything in
docs/
  01-architecture.md       design, data flow, guardrails, security, compliance
  02-local-setup-windows.md  Docker + ngrok + Claude key + setup script
  03-ghl-build-guide.md    build the master sub-account and snapshot (manual, once)
  04-client-onboarding-runbook.md  new client in 20-30 minutes
  05-testing-qa.md         automated suite, manual test script, SQL for QA
  06-demo-video-script.md  4:30 Loom script
  07-sales-kit.md          packaging and pricing to sell it again
  08-troubleshooting.md
ghl/message-templates.md   every SMS / email in the snapshot (AU Spam Act compliant)
n8n/workflows/*.json       the 9 n8n workflows (generated, importable)
build/                     generator for the workflows (edit here, then: python build/build_workflows.py)
prompts/                   Claude system prompts (qualification, replies, nudges)
config/clients/*.json      client profiles (2 demo clients)
data/                      demo data: reactivation CSVs, test leads (fictional numbers 0491 570 xxx, example.com)
docker/                    docker-compose (Postgres + n8n + ngrok), VPS override with Caddy, DB schema
scripts/                   setup.ps1 / setup.sh, onboard-client, send-test-lead, upload-dbr, release-dbr
tests/                     mock GHL + Claude server, end-to-end test runner
proposal/                  Upwork proposal + architecture diagram
```

## n8n workflows

| Workflow | Trigger | Job |
|---|---|---|
| LCE-01 Lead Intake API | `POST /webhook/lce/intake` | Any lead source → clean → upsert into the right sub-account → starts speed-to-lead |
| LCE-02 AI Lead Qualification | GHL WF01 | Claude scores the lead; score/tier/summary on the contact; hot-lead tag; stage forward |
| LCE-03 AI Reply Handler | GHL WF03 | Reads the conversation, decides, replies on the same channel, books, hands off, nurtures, closes |
| LCE-04 AI Stalled & Quote Nudge | GHL WF06/WF07 | One personal follow-up written from the enquiry and conversation |
| LCE-05a DBR Upload | admin webhook | Cleans and queues an old-customer list |
| LCE-05b DBR Release | every 30 min + admin webhook | Paced release to GHL in business hours with a daily cap |
| LCE-06 Client Onboarding | admin webhook | Discovers IDs, saves config, writes secret + custom values, returns a checklist |
| LCE-07 Won Job Sync | GHL WF11 | Pushes won jobs to the client's job system |
| LCE-99 Error Handler | n8n error workflow | Logs errors, alerts Slack/Discord/Teams |

## Quick start

1. `docs/02-local-setup-windows.md` → `scripts\setup.ps1`
2. `docs/03-ghl-build-guide.md` → master sub-account → snapshot
3. `docs/04-client-onboarding-runbook.md` → `scripts\onboard-client.ps1`
4. `docs/05-testing-qa.md` → test, then go live

## Changing the engine

Workflows are generated from `build/build_workflows.py` and `prompts/`. Edit there, run `python build/build_workflows.py`, re-run the tests, then `scripts\setup.ps1` to re-import. Small tweaks made directly in the n8n editor are fine for experiments, but copy them back into the generator so nothing is lost on the next import.
