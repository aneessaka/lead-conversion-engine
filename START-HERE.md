# START HERE: what to do, in order

Everything technical is already built and tested. What's left needs your hands (accounts, GHL clicks, recording). Tick as you go.

## Day 1 (about 1.5 hours): accounts + engine running

- [ ] Create accounts: **ngrok** (free), **Anthropic console** (add US$5 credit), **GHL trial**.
- [ ] Install **Docker Desktop**, unzip this kit to `C:\LCE\lead-conversion-engine`.
- [ ] Fill `docker\.env` and run `scripts\setup.ps1` → `docs/02-local-setup-windows.md`.
- [ ] Open http://localhost:5678, create the owner account, check the 9 LCE workflows are Published and both credentials test OK.
- [ ] Save the admin key and the 5 webhook URLs the script printed.

## Day 2 (3 to 4 hours): the GHL master + snapshot

- [ ] Build `LCE Master Template` → `docs/03-ghl-build-guide.md` sections 2-10 (fields, values, tags, pipeline, calendar, form, token, 12 workflows). Copy the message text from `ghl/message-templates.md`.
- [ ] Onboard the master as a test client and run the manual test (section 11).
- [ ] Save snapshot `LCE v1.0`.

## Day 3 (2 hours): two demo clients + test

- [ ] Create `Sunpeak Solar & Batteries (Demo)` and `Harbourline Plumbing & Gas (Demo)` from the snapshot, publish their workflows.
- [ ] For each: Private Integration token → put `location_id` + `ghl_token` into `config\clients\*.json` → `scripts\onboard-client.ps1` → all `[OK]`.
- [ ] No SMS number in the trial? Set `"default_channel": "Email"` in both profiles before onboarding. The AI always answers on the channel the lead used; this default is only for follow-ups that start without a conversation.
- [ ] Put the chat widget on a one-page funnel for each (for the video).
- [ ] Run the manual test in `docs/05-testing-qa.md` with your own email. Note anything the real AI says that you don't like and tighten `business_context`.
- [ ] Test reactivation safely: make a 3-row CSV with your own email (columns `first_name,email,suburb,last_service`), run `scripts\upload-dbr.ps1 -Client sunpeak-solar -Csv .\me.csv -Batch selftest`, then `scripts\release-dbr.ps1 -Client sunpeak-solar -Force`. In GHL the 3 contacts should appear with tag `lce-dbr` and be enrolled in WF08. (WF08's first email is on day 5; to see it straight away, set that wait to 1 minute while testing.)
- [ ] Before uploading the big demo list for the video, stop it from ever being sent (its emails are example.com and would bounce, which hurts the trial's sending reputation):
  ```powershell
  cd docker
  docker compose exec postgres psql -U lce -d lce -c "UPDATE lce.clients SET dbr_daily_cap = 0 WHERE client_slug = 'sunpeak-solar';"
  ```
  Then `scripts\upload-dbr.ps1 -Client sunpeak-solar -Csv .\data\dbr_sunpeak_solar.csv -Batch demo`. Upload only queues; with a cap of 0 the 30-minute schedule releases nothing. Re-running onboarding resets the cap from the profile, so run the UPDATE again after any re-onboard.

## Day 3 (1 hour): video + proposal

- [ ] Record the demo → `docs/06-demo-video-script.md`.
- [ ] Open `proposal/upwork-proposal.txt`, paste your Loom link, attach `proposal/architecture.png`, submit.

## If you get the job

- Rebuild the snapshot inside the client's own GHL agency (or share yours), deploy n8n on a VPS (`docs/02` bottom section), and run the onboarding runbook for each of their clients.
- Keep this repo private. It's your speed advantage for every similar job (`docs/07-sales-kit.md`).

## Where things usually go wrong

- Custom field keys not matching → onboarding tells you which ones.
- Webhook action missing the `secret` or `location_id` row → `lce.events` shows "rejected".
- Workflows left in Draft after loading a snapshot → publish all 12.
- PC asleep during testing → GHL can't reach n8n. Keep it awake, or move to a VPS.
