# Local setup on Windows (Docker + n8n + ngrok + Claude)

Goal: n8n running on your PC, reachable from GoHighLevel through a fixed public HTTPS URL, with all LCE workflows imported and live.
Time: 30 to 45 minutes.

## What you need

| Thing | Cost | Where |
|---|---|---|
| Docker Desktop | free | docker.com/products/docker-desktop |
| ngrok account (free static domain) | free | ngrok.com |
| Anthropic API key | pay as you go, $5 credit is plenty for testing | console.anthropic.com |
| GHL trial | free for the trial | gohighlevel.com |

---

## Step 1. Install Docker Desktop

1. Download and install Docker Desktop for Windows. Keep "Use WSL 2" ticked.
2. Restart the PC when asked. Open Docker Desktop once and wait until it says **Engine running**.
3. Open PowerShell and check:
   ```powershell
   docker --version
   docker compose version
   ```
   Both must print a version.

## Step 2. Put the kit in a simple folder

Unzip to `C:\LCE\lead-conversion-engine`. Avoid OneDrive, Desktop or paths with spaces. Docker file sharing is happier with short local paths.

## Step 3. ngrok: token + free static domain

1. Sign up at ngrok.com.
2. Dashboard > **Your Authtoken** > copy it.
3. Dashboard > **Domains** > claim your free static domain. Copy the domain only, without `https://` (for example `calm-otter-quick.ngrok-free.app`).

The static domain matters: the webhook URLs you paste into GHL never change, even after a restart.

## Step 4. Claude API key

1. console.anthropic.com > **Billing**: add a small credit (US$5 is enough for weeks of testing).
2. **API Keys > Create Key**, name it `lce-n8n`, copy it (starts with `sk-ant-`).

Cost reality check: the engine uses Claude Haiku 4.5 by default (US$1 per million input tokens, US$5 per million output). One AI reply uses roughly 2,500 input and 200 output tokens, so about US$0.004. A client with 1,000 AI replies a month costs about US$4 in AI.

## Step 5. Fill in the .env file

```powershell
cd C:\LCE\lead-conversion-engine
copy docker\.env.example docker\.env
notepad docker\.env
```

Fill every line:

- `POSTGRES_PASSWORD`: any strong password, letters and numbers only.
- `N8N_ENCRYPTION_KEY`: 36 random characters. Make one with:
  ```powershell
  -join ((48..57)+(97..122) | Get-Random -Count 36 | % {[char]$_})
  ```
  Save it somewhere safe too. If it's lost, n8n can't read its saved credentials.
- `PUBLIC_DOMAIN`: your ngrok domain from Step 3.
- `NGROK_AUTHTOKEN`: from Step 3.
- `ANTHROPIC_API_KEY`: from Step 4.

## Step 6. Run the setup script

```powershell
cd C:\LCE\lead-conversion-engine
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

It will:
1. start Postgres, n8n and ngrok,
2. import the two credentials (Postgres + Claude), the API key file is deleted right after,
3. import the 9 LCE workflows,
4. publish (activate) them,
5. restart n8n,
6. print your **admin key** and the **5 webhook URLs** for GHL.

Copy that output into a text file. You'll paste the webhook URLs into the GHL workflows.

First run downloads the Docker images (about 1 GB), so give it a few minutes.

## Step 7. Open n8n and check it

1. Open http://localhost:5678 and create your owner account (first visit only).
2. **Workflows**: you should see LCE-01 to LCE-07 and LCE-99, all **Published**.
3. **Credentials**: open `LCE Anthropic` and `LCE Postgres`, click **Test**. Both should pass.
4. Open `https://YOUR-DOMAIN/healthz` in a browser. The free ngrok plan shows a warning page once; click **Visit Site**. You should see `{"status":"ok"}`. (GHL's server-to-server webhooks don't see that warning page.)
5. http://localhost:4040 is the ngrok inspector. It shows every request GHL sends you. Very handy when testing.

## Everyday commands

Run these inside `C:\LCE\lead-conversion-engine\docker`:

| What | Command |
|---|---|
| Start everything | `docker compose up -d` |
| Stop everything (data is kept) | `docker compose down` |
| See n8n logs | `docker compose logs -f n8n` |
| Open the LCE database | `docker compose exec postgres psql -U lce -d lce` |
| After editing workflows in the repo | run `scripts\setup.ps1` again (safe to re-run) |

Your PC has to be on for GHL to reach n8n. For real clients, move to a VPS (below).

## Moving to a VPS later (for paying clients)

A small VPS (2 vCPU, 4 GB RAM, e.g. Hetzner CX22 or DigitalOcean) is enough for dozens of clients.

1. Point a DNS A record (e.g. `n8n.yourdomain.com`) to the VPS IP.
2. On the VPS: install Docker, copy this folder, fill `docker/.env` with `PUBLIC_DOMAIN=n8n.yourdomain.com`.
3. Run `LCE_VPS=1 bash scripts/setup.sh`. Caddy gets the HTTPS certificate automatically and ngrok is not used.
4. Update the webhook URLs in the master GHL snapshot and in each client's workflows (search and replace the domain).
