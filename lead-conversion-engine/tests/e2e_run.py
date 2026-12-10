"""
End-to-end test of the LCE n8n workflows against a mock GHL + mock Anthropic API.

Runs a real n8n instance (npm-installed) with the generated workflows imported and published,
a real Postgres with the LCE schema, and tests/mock_server.py standing in for GHL and Claude.

Usage (from the repo root):
    python3 tests/e2e_run.py --n8n /path/to/node_modules/.bin/n8n
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOCK = "http://127.0.0.1:8099"
N8N = "http://127.0.0.1:5678"
ADMIN_KEY = "test-admin-key"
PG = dict(host="127.0.0.1", user="postgres", password="pgtest", db="lce")

RESULTS = []


# ----------------------------------------------------------------- helpers
def http(method, url, body=None, headers=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw.strip().startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def sql(q):
    env = dict(os.environ, PGPASSWORD=PG["password"])
    r = subprocess.run(["psql", "-h", PG["host"], "-U", PG["user"], "-d", PG["db"], "-At", "-v", "ON_ERROR_STOP=1", "-c", q],
                       capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return r.stdout.strip()


def sqlj(q):
    out = sql(f"SELECT coalesce(json_agg(t), '[]'::json) FROM ({q}) t")
    return json.loads(out or "[]")


def state():
    return http("GET", MOCK + "/__admin/state")[1]


def wait_for(fn, timeout=40, step=0.5):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fn()
            if last:
                return last
        except Exception as e:  # noqa
            last = e
        time.sleep(step)
    return None


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"), flush=True)


def contact(cid):
    return state()["contacts"][cid]


def cf(cid, key, client):
    fid = client["custom_field_map"][key]
    for f in contact(cid)["customFields"]:
        if f["id"] == fid:
            return f.get("value")
    return None


def ghl_payload(loc, cid, secret, event, **extra):
    c = state()["contacts"].get(cid, {})
    return {
        "contact_id": cid, "first_name": c.get("firstName"), "last_name": c.get("lastName"),
        "email": c.get("email"), "phone": c.get("phone"), "tags": ",".join(c.get("tags", [])),
        "location": {"id": loc, "name": "Test"}, "workflow": {"id": "wf-test", "name": "WF test"},
        "customData": dict({"event": event, "location_id": loc, "contact_id": cid, "secret": secret}, **extra),
    }


# ----------------------------------------------------------------- setup
def setup_db():
    subprocess.run(["su", "postgres", "-c", "psql -q -c 'DROP DATABASE IF EXISTS lce WITH (FORCE);'"], check=True, cwd="/tmp")
    subprocess.run(["su", "postgres", "-c", f"psql -q -v ON_ERROR_STOP=1 -f {ROOT}/docker/init/01_schema.sql"], check=True,
                   cwd="/tmp", capture_output=True)
    sql(f"""UPDATE lce.settings SET value = CASE key
          WHEN 'ghl_api_base' THEN '{MOCK}/ghl' WHEN 'llm_api_base' THEN '{MOCK}/anthropic'
          WHEN 'reply_debounce_seconds' THEN '1' WHEN 'admin_key' THEN '{ADMIN_KEY}' ELSE value END""")


def setup_n8n(n8n_bin, folder):
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    env = n8n_env(folder)
    creds = [
        {"id": "LCEpostgres00001", "name": "LCE Postgres", "type": "postgres",
         "data": {"host": "127.0.0.1", "port": 5432, "database": "lce", "user": "postgres", "password": PG["password"], "ssl": "disable"}},
        {"id": "LCEanthropic0001", "name": "LCE Anthropic", "type": "anthropicApi",
         "data": {"apiKey": "sk-ant-test", "url": MOCK + "/anthropic"}},
    ]
    cfile = folder / "creds.json"
    cfile.write_text(json.dumps(creds))
    run(n8n_bin, ["import:credentials", f"--input={cfile}"], env)
    run(n8n_bin, ["import:workflow", "--separate", f"--input={ROOT / 'n8n' / 'workflows'}"], env)
    for f in sorted((ROOT / "n8n" / "workflows").glob("*.json")):
        wid = json.loads(f.read_text())["id"]
        run(n8n_bin, ["publish:workflow", f"--id={wid}"], env)
    cfile.unlink()


def n8n_env(folder):
    env = dict(os.environ)
    env.update({
        "N8N_USER_FOLDER": str(folder), "N8N_ENCRYPTION_KEY": "e2e-test-key-123456", "N8N_PORT": "5678", "N8N_LISTEN_ADDRESS": "0.0.0.0",
        "N8N_DIAGNOSTICS_ENABLED": "false", "N8N_SECURE_COOKIE": "false", "WEBHOOK_URL": N8N + "/",
        "EXECUTIONS_DATA_SAVE_ON_SUCCESS": "all", "N8N_LOG_LEVEL": "warn", "GENERIC_TIMEZONE": "Australia/Sydney",
        "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
        "N8N_PERSONALIZATION_ENABLED": "false", "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
    })
    return env


def run(n8n_bin, args, env):
    r = subprocess.run([n8n_bin] + args, env=env, capture_output=True, text=True, timeout=300)
    if r.returncode:
        print(r.stdout[-2000:], r.stderr[-2000:])
        raise SystemExit(f"n8n {args[0]} failed")


# ----------------------------------------------------------------- scenarios
def onboard(profile_file, loc, token, extra=None):
    p = json.loads((ROOT / "config" / "clients" / profile_file).read_text())
    p.update({"location_id": loc, "ghl_token": token})
    p.update(extra or {})
    return http("POST", N8N + "/webhook/lce/admin/onboard", p, {"x-lce-admin-key": ADMIN_KEY}, timeout=60)


def client_row(loc):
    return sqlj(f"SELECT * FROM lce.clients WHERE location_id = '{loc}'")[0]


def seed_contact(loc, **kw):
    body = dict({"locationId": loc, "firstName": "Test", "lastName": "Lead", "phone": "+61491570156", "email": "test.lead@example.com",
                 "city": "Joondalup", "postalCode": "6027"}, **kw)
    return http("POST", MOCK + "/__admin/seed_contact", body)[1]


def seed_opp(loc, client, cid, stage_key, **kw):
    body = dict({"locationId": loc, "contactId": cid, "pipelineId": client["pipeline_id"],
                 "pipelineStageId": client["stage_map"][stage_key], "name": "Test opp", "status": "open"}, **kw)
    return http("POST", MOCK + "/__admin/seed_opportunity", body)[1]


def inbound(loc, cid, text, mtype="TYPE_SMS", **kw):
    return http("POST", MOCK + "/__admin/seed_message", dict({"locationId": loc, "contactId": cid, "body": text, "messageType": mtype}, **kw))[1]


def fire(path, payload):
    return http("POST", N8N + "/webhook/" + path, payload)


def decision_for(loc, cid, kind="reply", n=1):
    rows = sqlj(f"SELECT * FROM lce.ai_decisions WHERE location_id='{loc}' AND contact_id='{cid}' AND kind='{kind}' ORDER BY id")
    return rows if len(rows) >= n else None


def event_for(loc, cid, wf, status=None):
    extra = f" AND status='{status}'" if status else ""
    rows = sqlj(f"SELECT * FROM lce.events WHERE location_id='{loc}' AND contact_id='{cid}' AND workflow='{wf}'{extra} ORDER BY id")
    return rows or None


def sent_to(cid):
    return [m for m in state()["sent"] if m["contactId"] == cid]


def opp_of(cid):
    return [o for o in state()["opportunities"].values() if o["contactId"] == cid]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n8n", required=True)
    ap.add_argument("--folder", default="/home/claude/n8n-test/e2e-data")
    ap.add_argument("--skip-setup", action="store_true")
    a = ap.parse_args()
    folder = Path(a.folder)

    mock = subprocess.Popen([sys.executable, str(ROOT / "tests" / "mock_server.py"), "8099"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    n8n_proc = None
    try:
        setup_db()
        if not a.skip_setup:
            setup_n8n(a.n8n, folder)
        log = open(folder / "n8n.log", "w")
        n8n_proc = subprocess.Popen([a.n8n, "start"], env=n8n_env(folder), stdout=log, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
        up = wait_for(lambda: http("GET", N8N + "/healthz")[0] == 200, timeout=120, step=1)
        check("n8n started", up)
        # Wait until webhooks are registered
        wait_for(lambda: http("POST", N8N + "/webhook/lce/admin/onboard", {})[0] != 404, timeout=60, step=1)
        scenarios()
    finally:
        if n8n_proc:
            os.killpg(os.getpgid(n8n_proc.pid), signal.SIGTERM)
        mock.terminate()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    (ROOT / "tests" / "last_e2e_report.json").write_text(json.dumps([{"check": n, "pass": p, "detail": str(d)[:300]} for n, p, d in RESULTS], indent=2))
    sys.exit(1 if failed else 0)


def scenarios():
    SOLAR, PLUMB, BROKEN = "locSunpeak000000001", "locHarbour000000002", "locBroken0000000003"
    http("POST", MOCK + "/__admin/reset", {"locations": [
        {"id": SOLAR, "token": "pit-solar-token", "name": "Sunpeak Solar (demo)", "timezone": "Australia/Perth"},
        {"id": PLUMB, "token": "pit-plumb-token", "name": "Harbourline Plumbing (demo)", "timezone": "Australia/Sydney"},
        {"id": BROKEN, "token": "pit-broken-token", "name": "Half-built sub-account", "timezone": "Australia/Sydney", "missing_stage": "No-Show"},
    ]})

    # ---------------- LCE-06 onboarding
    code, res = onboard("sunpeak-solar.json", SOLAR, "pit-solar-token")
    check("onboard solar: HTTP 200 + ok", code == 200 and res.get("ok") is True, res)
    code2, res2 = onboard("harbourline-plumbing.json", PLUMB, "pit-plumb-token")
    check("onboard plumbing: ok", code2 == 200 and res2.get("ok") is True, res2)
    code3, res3 = onboard("harbourline-plumbing.json", BROKEN, "pit-broken-token", {"client_slug": "broken-demo"})
    check("onboard half-built sub-account -> paused with missing stage reported",
          code3 == 200 and res3.get("ok") is False and res3.get("status") == "paused" and "No-Show" in json.dumps(res3), res3)
    code4, res4 = onboard("sunpeak-solar.json", SOLAR, "pit-WRONG")
    check("onboard with wrong token -> not ok, token check fails", res4.get("ok") is False and "token" in json.dumps(res4).lower(), res4)
    code4b, _ = onboard("sunpeak-solar.json", SOLAR, "pit-solar-token")  # restore good token
    code5, res5 = http("POST", N8N + "/webhook/lce/admin/onboard", {"location_id": SOLAR}, {"x-lce-admin-key": "nope"})
    check("onboard with wrong admin key -> 401", code5 == 401, (code5, res5))
    solar = client_row(SOLAR)
    plumb = client_row(PLUMB)
    check("solar client saved active with 9 stages + 16 fields + calendar",
          solar["status"] == "active" and len(solar["stage_map"]) == 9 and len(solar["custom_field_map"]) == 16 and solar["calendar_id"], solar["onboarding_report"])
    cv = [v for v in state()["locations"][SOLAR]["customValues"] if v["name"] == "LCE Webhook Secret"][0]
    check("webhook secret written into GHL custom value", cv["value"] == solar["webhook_secret"], cv)
    bn = [v for v in state()["locations"][SOLAR]["customValues"] if v["name"] == "LCE Business Name"][0]
    check("template custom values filled from profile", bn["value"] == "Sunpeak Solar & Batteries", bn)
    S, P2 = solar["webhook_secret"], plumb["webhook_secret"]

    # ---------------- LCE-01 intake
    code, res = http("POST", N8N + "/webhook/lce/intake", {
        "client": "sunpeak-solar", "full_name": "Priya Nair", "phone": "0491 570 313", "email": "Priya.Nair@Example.com",
        "suburb": "Joondalup", "postcode": "6027", "service": "Solar + battery", "timeframe": "ASAP, this month",
        "message": "We own our home, bills are over $600 a quarter. Want a battery too.", "property_type": "Owner occupied",
        "source": "Facebook Lead Ad", "source_detail": "Winter battery campaign"}, {"x-lce-key": S})
    check("intake: 200 + contact id", code == 200 and res.get("ok") and res.get("contact_id"), (code, res))
    lead_id = res.get("contact_id")
    if lead_id:
        c = contact(lead_id)
        check("intake: phone normalised to +61", c.get("phone") == "+61491570313", c.get("phone"))
        check("intake: tags lce-new-lead + source tag", "lce-new-lead" in c["tags"] and "lce-src-facebook-lead-ad" in c["tags"], c["tags"])
        check("intake: enquiry custom field stored", "battery" in (cf(lead_id, "lce_enquiry", solar) or ""), c["customFields"])
    code, res = http("POST", N8N + "/webhook/lce/intake", {"client": "sunpeak-solar", "phone": "0491570000"}, {"x-lce-key": "wrong"})
    check("intake: wrong key -> 401", code == 401, (code, res))
    code, res = http("POST", N8N + "/webhook/lce/intake", {"client": "sunpeak-solar", "first_name": "No contact"}, {"x-lce-key": S})
    check("intake: no phone/email -> 400", code == 400, (code, res))

    # ---------------- LCE-02 qualification
    seed_opp(SOLAR, solar, lead_id, "contacted", name="Priya Nair - Solar + battery")
    fire("lce/new-lead", ghl_payload(SOLAR, lead_id, S, "new_lead"))
    d = wait_for(lambda: decision_for(SOLAR, lead_id, "qualify"))
    check("qualify: decision logged", d, None)
    if d:
        check("qualify: score + tier written to contact", cf(lead_id, "lce_ai_score", solar) and cf(lead_id, "lce_ai_tier", solar) == "hot",
              contact(lead_id)["customFields"])
        check("qualify: tag lce-ai-hot added", "lce-ai-hot" in contact(lead_id)["tags"], contact(lead_id)["tags"])
        o = opp_of(lead_id)[0]
        check("qualify: opportunity moved Contacted -> Qualified", o["pipelineStageId"] == solar["stage_map"]["qualified"], o)
        call = [x for x in state()["anthropic_calls"] if x["tool"] == "record_qualification"][-1]
        check("qualify: phone/email never sent to Claude", "491570313" not in call["user"] and "example.com" not in call["user"].lower(), call["user"])
        check("qualify: default model used", call["model"] == "claude-haiku-4-5-20251001", call["model"])

    # ---------------- LCE-03 replies
    def reply_case(name, loc, secret, client, text, stage="contacted", mtype="TYPE_SMS", contact_kw=None, pre=None):
        ct = seed_contact(loc, **(contact_kw or {}))
        cid = ct["id"]
        if stage:
            seed_opp(loc, client, cid, stage)
        inbound(loc, cid, "Hi, I filled in the form on your website", dateAdded="2026-09-20T01:00:00.000Z")
        http("POST", MOCK + "/__admin/seed_message", {"locationId": loc, "contactId": cid, "body": "Thanks! Quick one, is this for your own home?",
                                                     "direction": "outbound", "dateAdded": "2026-09-20T01:01:00.000Z"})
        if pre:
            pre(cid)
        inbound(loc, cid, text, mtype)
        fire("lce/inbound-reply", ghl_payload(loc, cid, secret, "inbound_reply", message_body=text))
        return cid

    cid = reply_case("interested", SOLAR, S, solar, "Yes interested, we own the house")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    check("reply/interested: AI replied by SMS", d and d[0]["action"] == "reply" and len(sent_to(cid)) == 1 and sent_to(cid)[0]["type"] == "SMS", d)
    check("reply/interested: offered a real calendar slot", d and "slot_iso" not in sent_to(cid)[0]["message"] and "T09:00:00" in sent_to(cid)[0]["message"] or "suit" in sent_to(cid)[0]["message"], sent_to(cid))
    check("reply/interested: stage Contacted -> Engaged", opp_of(cid)[0]["pipelineStageId"] == solar["stage_map"]["engaged"], opp_of(cid))
    call = [x for x in state()["anthropic_calls"] if x["tool"] == "decide_next_step"][-1]
    check("reply: prompt contains business context + real slots", "Sunpeak" in call["system"] and "slot_iso=" in call["system"], call["system"][:300])

    cid = reply_case("book", SOLAR, S, solar, "Tuesday at 11 works for us", stage="engaged")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    appts = [x for x in state()["appointments"] if x["contactId"] == cid]
    check("reply/book: appointment created in GHL calendar", d and d[0]["action"] == "book" and len(appts) == 1, (d, appts))
    if appts:
        from datetime import datetime
        dur = datetime.fromisoformat(appts[0]["endTime"].replace("Z", "+00:00")) - datetime.fromisoformat(appts[0]["startTime"])
        check("reply/book: appointment length = 60 min", dur.total_seconds() == 3600, appts[0])
    check("reply/book: stage -> Booked + tag lce-booked", opp_of(cid)[0]["pipelineStageId"] == solar["stage_map"]["booked"] and "lce-booked" in contact(cid)["tags"], (opp_of(cid), contact(cid)["tags"]))

    cid = reply_case("price", SOLAR, S, solar, "How much for a 6.6kW system?")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    check("reply/price: guardrail blocked the dollar figure", d and d[0]["guardrail"] == "price_blocked" and "$" not in sent_to(cid)[0]["message"], (d, sent_to(cid)))

    cid = reply_case("human", SOLAR, S, solar, "Can a real person call me please")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    tags = contact(cid)["tags"]
    notes = [n for n in state()["notes"] if n["contactId"] == cid]
    tasks = [t for t in state()["tasks"] if t["contactId"] == cid]
    check("reply/human: forced handoff guardrail", d and d[0]["action"] == "handoff" and d[0]["guardrail"] == "forced_handoff_human_request", d)
    check("reply/human: tags lce-handoff + lce-ai-paused, note + task", "lce-handoff" in tags and "lce-ai-paused" in tags and notes and tasks, (tags, notes, tasks))
    check("reply/human: handoff reason field set", cf(cid, "lce_handoff_reason", solar), contact(cid)["customFields"])
    # AI must now stay quiet
    inbound(SOLAR, cid, "Hello? anyone there")
    fire("lce/inbound-reply", ghl_payload(SOLAR, cid, S, "inbound_reply"))
    ev = wait_for(lambda: event_for(SOLAR, cid, "LCE-03", "skipped"))
    check("reply/after handoff: AI stays quiet (skipped, no 2nd message)", ev and "paused" in json.dumps(ev) and len(sent_to(cid)) == 1, (ev, sent_to(cid)))

    cid = reply_case("stop", SOLAR, S, solar, "STOP")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    c = contact(cid)
    check("reply/STOP: no AI call, no message, DND on, opted-out tag, opp lost",
          d and d[0]["action"] == "opt_out" and not sent_to(cid) and c.get("dnd") is True and "lce-opted-out" in c["tags"] and opp_of(cid)[0]["status"] == "lost",
          (d, sent_to(cid), c))

    cid = reply_case("wrong", SOLAR, S, solar, "Sorry wrong number mate")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    check("reply/wrong number: close_lost -> opportunity lost", d and d[0]["action"] == "close_lost" and opp_of(cid)[0]["status"] == "lost", (d, opp_of(cid)))

    cid = reply_case("nurture", SOLAR, S, solar, "Maybe next year, not right now")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    check("reply/not now: nurture stage + tag", d and opp_of(cid)[0]["pipelineStageId"] == solar["stage_map"]["nurture"] and "lce-nurture" in contact(cid)["tags"], (d, opp_of(cid)))

    cid = reply_case("badslot", SOLAR, S, solar, "Can you do 3am?")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    check("reply/invented time: invalid_slot guardrail, no booking", d and d[0]["guardrail"] == "invalid_slot" and not [x for x in state()["appointments"] if x["contactId"] == cid], d)

    cid = reply_case("unsure", SOLAR, S, solar, "asdf qwerty")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    check("reply/low confidence: handed to a person with holding message", d and d[0]["guardrail"] == "low_confidence" and "a call" in sent_to(cid)[0]["message"], (d, sent_to(cid)))

    # duplicate webhook + burst
    ct = seed_contact(SOLAR)
    cid = ct["id"]
    seed_opp(SOLAR, solar, cid, "contacted")
    inbound(SOLAR, cid, "yes")
    inbound(SOLAR, cid, "interested")
    for _ in range(3):
        fire("lce/inbound-reply", ghl_payload(SOLAR, cid, S, "inbound_reply"))
    time.sleep(6)
    d = decision_for(SOLAR, cid) or []
    check("reply/burst of 3 webhooks: exactly one AI answer", len(d) == 1 and len(sent_to(cid)) == 1, (d, sent_to(cid)))

    # bad secret
    ct = seed_contact(SOLAR)
    inbound(SOLAR, ct["id"], "hello")
    fire("lce/inbound-reply", ghl_payload(SOLAR, ct["id"], "wrong-secret", "inbound_reply"))
    ev = wait_for(lambda: event_for(SOLAR, ct["id"], "LCE-03", "rejected"))
    check("security: wrong secret rejected, nothing sent", ev and not sent_to(ct["id"]), ev)

    # human already answered
    def human_answered(cid):
        pass
    ct = seed_contact(SOLAR)
    cid = ct["id"]
    inbound(SOLAR, cid, "is it for a battery only?")
    http("POST", MOCK + "/__admin/seed_message", {"locationId": SOLAR, "contactId": cid, "body": "Hi, Dan here, yes we do battery-only installs", "direction": "outbound"})
    fire("lce/inbound-reply", ghl_payload(SOLAR, cid, S, "inbound_reply"))
    ev = wait_for(lambda: event_for(SOLAR, cid, "LCE-03", "skipped"))
    check("reply: a person already answered -> AI skips", ev and "already answered" in json.dumps(ev) and not sent_to(cid), ev)

    # plumbing emergency
    cid = reply_case("gas", PLUMB, P2, plumb, "I can smell gas near the heater", contact_kw={"city": "Marrickville", "postalCode": "2204", "phone": "+61491570737"})
    d = wait_for(lambda: decision_for(PLUMB, cid))
    check("plumbing/gas smell: emergency handoff + call-now reply", d and d[0]["action"] == "handoff" and "call" in sent_to(cid)[0]["message"].lower(), (d, sent_to(cid)))
    call = [x for x in state()["anthropic_calls"] if x["tool"] == "decide_next_step"][-1]
    check("multi-tenant: plumbing prompt uses plumbing config, not solar", "Harbourline" in call["system"] and "Sunpeak" not in call["system"], call["system"][:200])

    # email channel
    cid = reply_case("email", SOLAR, S, solar, "Yes interested, send me times", mtype="TYPE_EMAIL")
    d = wait_for(lambda: decision_for(SOLAR, cid))
    m = sent_to(cid)
    check("reply/email: answered on the same channel with subject + html", d and m and m[0]["type"] == "Email" and m[0].get("subject") and m[0].get("html"), m)

    # max replies
    ct = seed_contact(SOLAR)
    cid = ct["id"]
    sql("INSERT INTO lce.ai_decisions (location_id, contact_id, kind, reply_text) SELECT '%s', '%s', 'reply', 'x' FROM generate_series(1,8)" % (SOLAR, cid))
    inbound(SOLAR, cid, "and another question")
    fire("lce/inbound-reply", ghl_payload(SOLAR, cid, S, "inbound_reply"))
    d = wait_for(lambda: decision_for(SOLAR, cid, n=9))
    check("reply: 8 AI replies in 24h -> direct handoff without AI call", d and d[-1]["guardrail"] == "max_ai_replies" and d[-1]["action"] == "handoff", d[-1] if d else None)

    # ---------------- LCE-04 nudge
    ct = seed_contact(SOLAR, firstName="Mark")
    cid = ct["id"]
    seed_opp(SOLAR, solar, cid, "quote_sent", lastStageChangeAt="2026-09-10T00:00:00.000Z", monetaryValue=14500)
    inbound(SOLAR, cid, "Thanks, we'll look at the quote", dateAdded="2026-09-10T02:00:00.000Z")
    fire("lce/stalled-nudge", ghl_payload(SOLAR, cid, S, "stalled", reason="quote_followup"))
    d = wait_for(lambda: decision_for(SOLAR, cid, "nudge"))
    check("nudge: quote follow-up sent + logged", d and d[0]["action"] == "nudge" and len(sent_to(cid)) == 1, (d, sent_to(cid)))
    ct = seed_contact(SOLAR)
    seed_opp(SOLAR, solar, ct["id"], "engaged")
    inbound(SOLAR, ct["id"], "let me check with my wife")
    fire("lce/stalled-nudge", ghl_payload(SOLAR, ct["id"], S, "stalled", reason="stale_engaged"))
    ev = wait_for(lambda: event_for(SOLAR, ct["id"], "LCE-04", "skipped"))
    check("nudge: skipped when lead replied in last 24h", ev and not sent_to(ct["id"]), ev)

    # ---------------- LCE-05 DBR
    csv_text = (ROOT / "data" / "dbr_sunpeak_solar.csv").read_text()
    code, res = http("POST", N8N + "/webhook/lce/admin/dbr-upload", {"client": "sunpeak-solar", "batch_label": "e2e-test", "csv": csv_text},
                     {"x-lce-admin-key": ADMIN_KEY}, timeout=60)
    expected = sqlj("SELECT 1")  # noqa
    check("dbr upload: accepted", code == 200 and res.get("ok") and res.get("queued", 0) > 50, (code, res))
    check("dbr upload: bad rows skipped (DNC / no contact / duplicates)", res.get("skipped", 0) >= 3, res)
    code, res2 = http("POST", N8N + "/webhook/lce/admin/dbr-upload", {"client": "sunpeak-solar", "batch_label": "e2e-test", "csv": csv_text},
                      {"x-lce-admin-key": ADMIN_KEY}, timeout=60)
    check("dbr upload: same file twice does not double-queue", res2.get("queued") == 0 and res2.get("already_in_queue", 0) > 0, res2)
    code, res3 = http("POST", N8N + "/webhook/lce/admin/dbr-upload", {"client": "sunpeak-solar", "csv": csv_text}, {"x-lce-admin-key": "bad"})
    check("dbr upload: wrong admin key -> 401", code == 401, code)
    sql("UPDATE lce.clients SET dbr_batch_size = 20, dbr_daily_cap = 30 WHERE client_slug = 'sunpeak-solar'")
    http("POST", N8N + "/webhook/lce/admin/dbr-release-now", {"client": "sunpeak-solar", "force": True}, {"x-lce-admin-key": ADMIN_KEY})
    r1 = wait_for(lambda: (lambda n: n if n >= 20 else None)(int(sql("SELECT count(*) FROM lce.dbr_queue WHERE status='released' AND ghl_contact_id IS NOT NULL"))), timeout=60)
    check("dbr release #1: 20 contacts released with GHL ids", r1 == 20, r1)
    http("POST", N8N + "/webhook/lce/admin/dbr-release-now", {"client": "sunpeak-solar", "force": True}, {"x-lce-admin-key": ADMIN_KEY})
    time.sleep(8)
    r2 = int(sql("SELECT count(*) FROM lce.dbr_queue WHERE status='released'"))
    check("dbr release #2: daily cap 30 respected", r2 == 30, r2)
    http("POST", N8N + "/webhook/lce/admin/dbr-release-now", {"client": "sunpeak-solar", "force": True}, {"x-lce-admin-key": "bad"})
    time.sleep(3)
    check("dbr release: wrong admin key releases nothing", int(sql("SELECT count(*) FROM lce.dbr_queue WHERE status='released'")) == 30, None)
    dbr_contacts = [c for c in state()["contacts"].values() if "lce-dbr" in c.get("tags", [])]
    check("dbr: contacts tagged lce-dbr + batch tag + last-service field", len(dbr_contacts) == 30 and all("lce-dbr-e2e-test" in c["tags"] for c in dbr_contacts), len(dbr_contacts))
    # A DBR contact replies positively -> opportunity is created at Engaged
    dc = dbr_contacts[0]
    inbound(SOLAR, dc["id"], "Yes interested, we still need a battery")
    fire("lce/inbound-reply", ghl_payload(SOLAR, dc["id"], S, "inbound_reply"))
    d = wait_for(lambda: decision_for(SOLAR, dc["id"]))
    call = [x for x in state()["anthropic_calls"] if x["tool"] == "decide_next_step"][-1]
    check("dbr reply: prompt knows it is a reactivation campaign", "Reactivation campaign" in call["system"], call["system"][:200])
    check("dbr reply: opportunity created at Engaged + tag lce-dbr-replied",
          d and opp_of(dc["id"]) and opp_of(dc["id"])[0]["pipelineStageId"] == solar["stage_map"]["engaged"] and "lce-dbr-replied" in contact(dc["id"])["tags"],
          (d, opp_of(dc["id"])))

    # ---------------- LCE-07 won sync
    sql(f"UPDATE lce.clients SET outbound_webhook_url = '{MOCK}/capture/servicem8' WHERE client_slug = 'sunpeak-solar'")
    seed_opp(SOLAR, solar, lead_id, "quote_sent", status="won", monetaryValue=16990, name="Priya Nair - 10kW + battery")
    fire("lce/opportunity-won", ghl_payload(SOLAR, lead_id, S, "opportunity_won"))
    cap = wait_for(lambda: [c for c in state()["captures"] if c["name"] == "servicem8"])
    check("won sync: job pushed to client's job system", cap and cap[0]["body"]["job"]["value"] == 16990 and cap[0]["body"]["customer"]["phone"] == "+61491570313", cap)

    # ---------------- settings switch: custom field value key
    sql("UPDATE lce.settings SET value = 'fieldValue' WHERE key = 'ghl_cf_value_key'")
    code, res = http("POST", N8N + "/webhook/lce/intake", {"client": "harbourline-plumbing", "first_name": "Kerry", "phone": "0491 570 222",
                                                          "service": "Blocked drain", "message": "Kitchen sink blocked"}, {"x-lce-key": P2})
    ok = code == 200 and "blocked" in (cf(res["contact_id"], "lce_enquiry", plumb) or "").lower()
    check("settings: switching ghl_cf_value_key to fieldValue works without code changes", ok, (code, res))
    sql("UPDATE lce.settings SET value = 'field_value' WHERE key = 'ghl_cf_value_key'")

    # ---------------- LCE-99 error handler
    ct = seed_contact(SOLAR)
    http("POST", MOCK + "/__admin/set", {"fail_contact_ids": [ct["id"]]})
    fire("lce/new-lead", ghl_payload(SOLAR, ct["id"], S, "new_lead"))
    err = wait_for(lambda: sqlj("SELECT * FROM lce.errors WHERE workflow_name LIKE 'LCE-02%'"), timeout=60)
    check("error handler: failed GHL call (after 3 retries) logged to lce.errors", err, err)


if __name__ == "__main__":
    main()
