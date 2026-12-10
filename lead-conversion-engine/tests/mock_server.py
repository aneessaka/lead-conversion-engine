"""
Mock GoHighLevel API v2 + mock Anthropic Messages API for offline testing of the LCE n8n workflows.

  GHL mock:        http://localhost:8099/ghl/...
  Anthropic mock:  http://localhost:8099/anthropic/v1/messages
  Capture sink:    http://localhost:8099/capture/<name>   (records any POST, e.g. outbound CRM webhook)
  Admin:           GET /__admin/state   POST /__admin/reset   POST /__admin/seed_message   POST /__admin/set

Stdlib only. The GHL mock is deliberately strict in the places real GHL is strict
(auth header, Version header, unknown properties on contact update -> 422) so the workflows
are tested against the same failure modes.
"""
import json
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

LOCK = threading.RLock()
STATE = {}


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def new_id(prefix=""):
    return prefix + uuid.uuid4().hex[:20]


STAGES = ["New Lead", "Contacted", "Engaged", "Qualified", "Booked", "No-Show", "Assessed", "Quote Sent", "Nurture"]
FIELDS = [
    ("LCE Service Type", "lce_service_type", "TEXT"),
    ("LCE Enquiry", "lce_enquiry", "LARGE_TEXT"),
    ("LCE Timeframe", "lce_timeframe", "TEXT"),
    ("LCE Property Type", "lce_property_type", "TEXT"),
    ("LCE Budget", "lce_budget", "TEXT"),
    ("LCE AI Score", "lce_ai_score", "NUMERICAL"),
    ("LCE AI Tier", "lce_ai_tier", "TEXT"),
    ("LCE AI Summary", "lce_ai_summary", "LARGE_TEXT"),
    ("LCE AI Last Intent", "lce_ai_last_intent", "TEXT"),
    ("LCE AI Last Reply At", "lce_ai_last_reply_at", "TEXT"),
    ("LCE Handoff Reason", "lce_handoff_reason", "TEXT"),
    ("LCE Source Detail", "lce_source_detail", "TEXT"),
    ("LCE Last Service", "lce_last_service", "TEXT"),
    ("LCE Last Job Date", "lce_last_job_date", "TEXT"),
    ("LCE Quote Value", "lce_quote_value", "TEXT"),
    ("LCE Campaign", "lce_campaign", "TEXT"),
]


def make_location(loc_id, token, name, tz, missing_stage=None):
    pipeline_id = new_id("pipe")
    stages = [{"id": new_id("stg"), "name": s, "position": i} for i, s in enumerate(STAGES) if s != missing_stage]
    return {
        "id": loc_id,
        "token": token,
        "name": name,
        "timezone": tz,
        "customFields": [
            {"id": new_id("cf"), "name": n, "fieldKey": "contact." + k, "dataType": t, "model": "contact"}
            for n, k, t in FIELDS
        ],
        "customValues": [
            {"id": new_id("cv"), "name": "LCE Webhook Secret", "fieldKey": "{{ custom_values.lce_webhook_secret }}", "value": "replace-me"},
            *[{"id": new_id("cv"), "name": n, "fieldKey": "{{ custom_values." + n.lower().replace(" ", "_") + " }}", "value": ""}
              for n in ["LCE Business Name", "LCE Agent Name", "LCE Owner Name", "LCE Business Phone", "LCE Booking Link",
                        "LCE Review Link", "LCE Service Area", "LCE DBR Topic"]],
        ],
        "pipelines": [
            {"id": new_id("pipe_other"), "name": "Marketing Pipeline", "stages": [{"id": new_id("stg"), "name": "Lead"}]},
            {"id": pipeline_id, "name": "LCE Lead Conversion", "stages": stages},
        ],
        "calendars": [{"id": new_id("cal"), "name": "LCE Site Assessment", "locationId": loc_id}],
        "users": [{"id": new_id("usr"), "name": "Owner", "email": "owner@example.com"}],
    }


def reset_state():
    with LOCK:
        STATE.clear()
        STATE.update({
            "locations": {},
            "contacts": {},
            "conversations": {},
            "opportunities": {},
            "appointments": [],
            "notes": [],
            "tasks": [],
            "sent": [],
            "captures": [],
            "calls": [],
            "fail_contact_ids": [],
            "anthropic_calls": [],
        })


reset_state()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ---------- helpers ----------
    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except Exception:
            return {"_raw": raw.decode("utf-8", "replace")}

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _route(self, method):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path.rstrip("/") or "/"
        body = self._body() if method in ("POST", "PUT", "DELETE") else {}
        try:
            if path.startswith("/__admin"):
                return self._admin(method, path, body)
            if path.startswith("/capture/"):
                with LOCK:
                    STATE["captures"].append({"name": path.split("/")[-1], "body": body, "headers": dict(self.headers)})
                return self._send(200, {"ok": True})
            if path.startswith("/anthropic/v1/messages"):
                return self._anthropic(body)
            if path.startswith("/ghl/"):
                return self._ghl(method, path[4:], q, body)
            return self._send(404, {"error": "not found"})
        except Exception as e:  # pragma: no cover
            import traceback
            traceback.print_exc()
            return self._send(500, {"error": str(e)})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")

    # ---------- admin ----------
    def _admin(self, method, path, body):
        if path == "/__admin/state":
            with LOCK:
                safe = json.loads(json.dumps(STATE))
            return self._send(200, safe)
        if path == "/__admin/reset":
            reset_state()
            locs = body.get("locations", [])
            with LOCK:
                for l in locs:
                    STATE["locations"][l["id"]] = make_location(l["id"], l["token"], l["name"], l["timezone"], l.get("missing_stage"))
                out = {k: v for k, v in STATE["locations"].items()}
            return self._send(200, out)
        if path == "/__admin/seed_contact":
            with LOCK:
                c = body
                c.setdefault("id", new_id("ct"))
                c.setdefault("tags", [])
                c.setdefault("customFields", [])
                c.setdefault("dnd", False)
                c.setdefault("dateAdded", now_iso())
                STATE["contacts"][c["id"]] = c
            return self._send(200, c)
        if path == "/__admin/seed_opportunity":
            with LOCK:
                o = body
                o.setdefault("id", new_id("opp"))
                o.setdefault("status", "open")
                o.setdefault("lastStageChangeAt", now_iso())
                STATE["opportunities"][o["id"]] = o
            return self._send(200, o)
        if path == "/__admin/seed_message":
            # body: contactId, locationId, body, direction, messageType
            with LOCK:
                conv = self._conv_for(body["contactId"], body["locationId"], create=True)
                msg = {
                    "id": body.get("id") or new_id("msg"),
                    "conversationId": conv["id"],
                    "contactId": body["contactId"],
                    "locationId": body["locationId"],
                    "body": body["body"],
                    "direction": body.get("direction", "inbound"),
                    "messageType": body.get("messageType", "TYPE_SMS"),
                    "dateAdded": body.get("dateAdded") or now_iso(),
                    "status": "delivered",
                }
                conv["messages"].append(msg)
                conv["lastMessageDate"] = int(time.time() * 1000)
            return self._send(200, msg)
        if path == "/__admin/set":
            with LOCK:
                for k, v in body.items():
                    STATE[k] = v
            return self._send(200, {"ok": True})
        return self._send(404, {})

    # ---------- GHL ----------
    def _auth(self, loc_id=None):
        auth = self.headers.get("Authorization", "")
        ver = self.headers.get("Version", "")
        if not ver:
            return None, (400, {"message": "Version header is required"})
        m = re.match(r"Bearer\s+(.+)", auth)
        if not m:
            return None, (401, {"message": "Invalid JWT"})
        tok = m.group(1).strip()
        with LOCK:
            for l in STATE["locations"].values():
                if l["token"] == tok:
                    if loc_id and loc_id != l["id"]:
                        return None, (403, {"message": "The token does not have access to this location"})
                    return l, None
        return None, (401, {"message": "Invalid Private Integration token"})

    def _conv_for(self, contact_id, loc_id, create=False):
        for c in STATE["conversations"].values():
            if c["contactId"] == contact_id:
                return c
        if not create:
            return None
        c = {"id": new_id("conv"), "contactId": contact_id, "locationId": loc_id, "messages": [], "lastMessageDate": 0}
        STATE["conversations"][c["id"]] = c
        return c

    def _contact_out(self, c):
        return {k: v for k, v in c.items()}

    def _ghl(self, method, path, q, body):
        parts = [p for p in path.split("/") if p]
        with LOCK:
            STATE["calls"].append({"method": method, "path": path, "query": q, "body": body, "version": self.headers.get("Version")})

        # --- locations ---
        if parts[0] == "locations":
            loc, err = self._auth(parts[1])
            if err:
                return self._send(*err)
            if len(parts) == 2 and method == "GET":
                return self._send(200, {"location": {"id": loc["id"], "name": loc["name"], "timezone": loc["timezone"], "country": "AU"}})
            if parts[2] == "customFields" and method == "GET":
                return self._send(200, {"customFields": loc["customFields"]})
            if parts[2] == "customValues" and method == "GET" and len(parts) == 3:
                return self._send(200, {"customValues": loc["customValues"]})
            if parts[2] == "customValues" and method == "PUT" and len(parts) == 4:
                for cv in loc["customValues"]:
                    if cv["id"] == parts[3]:
                        cv["value"] = body.get("value")
                        if body.get("name"):
                            cv["name"] = body["name"]
                        return self._send(200, {"customValue": cv})
                return self._send(404, {"message": "custom value not found"})
        loc, err = self._auth()
        if err:
            return self._send(*err)

        # --- pipelines / calendars / users ---
        if parts[:2] == ["opportunities", "pipelines"]:
            return self._send(200, {"pipelines": loc["pipelines"]})
        if parts[0] == "calendars" and len(parts) == 1:
            return self._send(200, {"calendars": loc["calendars"]})
        if parts[0] == "calendars" and len(parts) == 3 and parts[2] == "free-slots":
            start = int(q.get("startDate", "0")) / 1000
            base = datetime.fromtimestamp(start, timezone.utc)
            out = {}
            for d in range(1, 4):
                day = (base + timedelta(days=d)).strftime("%Y-%m-%d")
                out[day] = {"slots": [f"{day}T09:00:00+08:00", f"{day}T11:00:00+08:00", f"{day}T14:00:00+08:00"]}
            out["traceId"] = new_id("tr")
            return self._send(200, out)
        if parts[:3] == ["calendars", "events", "appointments"] and method == "POST":
            for f in ("calendarId", "locationId", "contactId", "startTime"):
                if not body.get(f):
                    return self._send(422, {"message": f"{f} is required"})
            appt = dict(body, id=new_id("appt"))
            with LOCK:
                STATE["appointments"].append(appt)
            return self._send(201, appt)
        if parts[0] == "users":
            return self._send(200, {"users": loc["users"]})

        # --- contacts ---
        if parts[0] == "contacts":
            if len(parts) == 2 and parts[1] == "upsert" and method == "POST":
                with LOCK:
                    existing = None
                    for c in STATE["contacts"].values():
                        if c.get("locationId") == body.get("locationId") and (
                            (body.get("phone") and c.get("phone") == body.get("phone")) or
                            (body.get("email") and c.get("email") == body.get("email"))):
                            existing = c
                    if existing:
                        for k, v in body.items():
                            if k == "customFields":
                                self._apply_cf(existing, v)
                            elif k != "tags":
                                existing[k] = v
                        return self._send(200, {"new": False, "contact": existing})
                    c = {k: v for k, v in body.items() if k != "customFields"}
                    c["id"] = new_id("ct")
                    c["tags"] = list(body.get("tags") or [])
                    c["customFields"] = []
                    c["dnd"] = False
                    self._apply_cf(c, body.get("customFields") or [])
                    STATE["contacts"][c["id"]] = c
                    return self._send(201, {"new": True, "contact": c})
            cid = parts[1]
            with LOCK:
                c = STATE["contacts"].get(cid)
            if cid in STATE["fail_contact_ids"]:
                return self._send(500, {"message": "Internal server error (simulated)"})
            if not c:
                return self._send(400, {"message": "Contact not found"})
            if len(parts) == 2 and method == "GET":
                return self._send(200, {"contact": self._contact_out(c)})
            if len(parts) == 2 and method == "PUT":
                allowed = {"firstName", "lastName", "name", "email", "phone", "address1", "city", "state", "postalCode",
                           "website", "timezone", "dnd", "dndSettings", "tags", "customFields", "source", "country", "companyName", "assignedTo"}
                bad = [k for k in body if k not in allowed]
                if bad:
                    return self._send(422, {"message": [f"property {b} should not exist" for b in bad]})
                for cf in body.get("customFields", []):
                    extra = [k for k in cf if k not in ("id", "key", "field_value", "fieldValue")]
                    if extra or not ("field_value" in cf or "fieldValue" in cf):
                        return self._send(422, {"message": ["customFields items need id/key + field_value"]})
                with LOCK:
                    for k, v in body.items():
                        if k == "customFields":
                            self._apply_cf(c, v)
                        else:
                            c[k] = v
                return self._send(200, {"succeded": True, "contact": c})
            if len(parts) == 3 and parts[2] == "tags":
                tags = body.get("tags") or []
                if not tags:
                    return self._send(422, {"message": ["tags should not be empty"]})
                with LOCK:
                    if method == "POST":
                        for t in tags:
                            if t not in c["tags"]:
                                c["tags"].append(t)
                    elif method == "DELETE":
                        c["tags"] = [t for t in c["tags"] if t not in tags]
                return self._send(200 if method == "DELETE" else 201, {"tags": c["tags"]})
            if len(parts) == 3 and parts[2] == "notes" and method == "POST":
                n = {"id": new_id("note"), "contactId": cid, "body": body.get("body")}
                with LOCK:
                    STATE["notes"].append(n)
                return self._send(201, {"note": n})
            if len(parts) == 3 and parts[2] == "tasks" and method == "POST":
                if not body.get("title") or not body.get("dueDate"):
                    return self._send(422, {"message": ["title and dueDate required"]})
                t = dict(body, id=new_id("task"), contactId=cid)
                with LOCK:
                    STATE["tasks"].append(t)
                return self._send(201, {"task": t})

        # --- conversations ---
        if parts[0] == "conversations":
            if len(parts) == 2 and parts[1] == "search":
                with LOCK:
                    convs = [
                        {"id": c["id"], "contactId": c["contactId"], "locationId": c["locationId"], "lastMessageDate": c["lastMessageDate"]}
                        for c in STATE["conversations"].values()
                        if c["contactId"] == q.get("contactId") and c["locationId"] == q.get("locationId")
                    ]
                return self._send(200, {"conversations": convs, "total": len(convs)})
            if len(parts) == 3 and parts[2] == "messages" and method == "GET":
                with LOCK:
                    conv = STATE["conversations"].get(parts[1])
                    if not conv:
                        return self._send(404, {"message": "Conversation not found"})
                    msgs = list(reversed(conv["messages"]))[: int(q.get("limit", 20))]
                return self._send(200, {"messages": {"lastMessageId": msgs[-1]["id"] if msgs else None, "nextPage": False, "messages": msgs}})
            if len(parts) == 2 and parts[1] == "messages" and method == "POST":
                if body.get("type") not in ("SMS", "Email", "WhatsApp", "IG", "FB", "Custom", "Live_Chat", "InternalComment"):
                    return self._send(422, {"message": ["type must be a valid enum value"]})
                if not body.get("contactId"):
                    return self._send(422, {"message": ["contactId required"]})
                if body["type"] == "Email" and not (body.get("html") or body.get("message")):
                    return self._send(422, {"message": ["email needs html or message"]})
                with LOCK:
                    c = STATE["contacts"].get(body["contactId"])
                    conv = self._conv_for(body["contactId"], c["locationId"] if c else loc["id"], create=True)
                    mid = new_id("msg")
                    typemap = {"SMS": "TYPE_SMS", "Email": "TYPE_EMAIL", "Live_Chat": "TYPE_LIVE_CHAT", "FB": "TYPE_FACEBOOK", "IG": "TYPE_INSTAGRAM", "WhatsApp": "TYPE_WHATSAPP"}
                    conv["messages"].append({
                        "id": mid, "conversationId": conv["id"], "contactId": body["contactId"], "locationId": conv["locationId"],
                        "body": body.get("message") or body.get("html"), "direction": "outbound",
                        "messageType": typemap.get(body["type"], "TYPE_CUSTOM"), "dateAdded": now_iso(), "status": "sent"})
                    STATE["sent"].append(dict(body, _messageId=mid))
                return self._send(200, {"conversationId": conv["id"], "messageId": mid})

        # --- opportunities ---
        if parts[0] == "opportunities":
            if len(parts) == 2 and parts[1] == "search":
                with LOCK:
                    res = [o for o in STATE["opportunities"].values()
                           if o.get("locationId") == q.get("location_id")
                           and (not q.get("contact_id") or o.get("contactId") == q.get("contact_id"))
                           and (not q.get("pipeline_id") or o.get("pipelineId") == q.get("pipeline_id"))
                           and (not q.get("status") or q.get("status") == "all" or o.get("status") == q.get("status"))]
                return self._send(200, {"opportunities": res, "meta": {"total": len(res)}})
            if len(parts) == 1 and method == "POST":
                for f in ("pipelineId", "locationId", "name", "status", "contactId"):
                    if not body.get(f):
                        return self._send(422, {"message": [f"{f} should not be empty"]})
                o = dict(body, id=new_id("opp"), lastStageChangeAt=now_iso())
                with LOCK:
                    STATE["opportunities"][o["id"]] = o
                return self._send(201, {"opportunity": o})
            if len(parts) == 2 and method == "PUT":
                with LOCK:
                    o = STATE["opportunities"].get(parts[1])
                    if not o:
                        return self._send(404, {"message": "opportunity not found"})
                    if body.get("pipelineStageId") and body["pipelineStageId"] != o.get("pipelineStageId"):
                        o["lastStageChangeAt"] = now_iso()
                    o.update(body)
                return self._send(200, {"opportunity": o})
        return self._send(404, {"message": f"mock: no route for {method} {path}"})

    def _apply_cf(self, c, cfs):
        for cf in cfs:
            fid = cf.get("id")
            val = cf.get("field_value", cf.get("fieldValue", cf.get("value")))
            for existing in c["customFields"]:
                if existing["id"] == fid:
                    existing["value"] = val
                    break
            else:
                c["customFields"].append({"id": fid, "value": val})

    # ---------- Anthropic ----------
    def _anthropic(self, body):
        if not self.headers.get("x-api-key"):
            return self._send(401, {"type": "error", "error": {"type": "authentication_error", "message": "x-api-key header is required"}})
        if not self.headers.get("anthropic-version"):
            return self._send(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "anthropic-version header is required"}})
        tool = (body.get("tool_choice") or {}).get("name")
        system = body.get("system") or ""
        if isinstance(system, list):
            system = "\n".join(s.get("text", "") for s in system)
        user = ""
        for m in body.get("messages", []):
            if isinstance(m.get("content"), str):
                user += m["content"]
            else:
                user += "".join(p.get("text", "") for p in m["content"] if p.get("type") == "text")
        with LOCK:
            STATE["anthropic_calls"].append({"tool": tool, "model": body.get("model"), "system": system, "user": user})
        if tool == "record_qualification":
            out = mock_qualify(user)
        elif tool == "decide_next_step":
            out = mock_decide(system, user)
        elif tool == "write_nudge":
            out = {"message": "Hi, just checking in on the quote we sent for your system. Any questions I can pass on to the team?", "skip": False, "skip_reason": ""}
        else:
            return self._send(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "unknown tool"}})
        return self._send(200, {
            "id": "msg_" + uuid.uuid4().hex[:12], "type": "message", "role": "assistant", "model": body.get("model"),
            "content": [{"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:12], "name": tool, "input": out}],
            "stop_reason": "tool_use", "usage": {"input_tokens": 1200, "output_tokens": 180},
        })


def mock_qualify(user):
    u = user.lower()
    hot = sum(k in u for k in ["own", "asap", "this month", "quarter", "battery", "no hot water", "book"])
    disq = any(k in u for k in ["geraldton", "albany", "off-grid", "wollongong", "pool"])
    score = 12 if disq else min(95, 50 + hot * 12)
    return {
        "score": score, "disqualified": disq,
        "reasons": ["mock reason"],
        "service_type": "Solar + battery" if "solar" in u else ("Hot water replacement" if "hot water" in u else "Unknown"),
        "suburb": "", "timeframe": "", "property_type": "",
        "missing_info": [] if hot >= 2 else ["timeframe"],
        "first_question": "Is this for your own home, and roughly when are you hoping to get it done?",
        "summary": "Mock summary of the lead.",
    }


def latest_lead_message(user):
    m = re.search(r"LATEST MESSAGE FROM LEAD[^\n]*\n(.+?)(?:\n\n|$)", user, re.S)
    return (m.group(1) if m else user).strip().lower()


def mock_decide(system, user):
    msg = latest_lead_message(user)
    slots = re.findall(r"slot_iso=([0-9T:+\-.Z]+)", system)
    base = {"intent": "question", "confidence": 0.85, "action": "reply", "reply": "Happy to help. Is it for your own home?",
            "slot_iso": "", "handoff_reason": "", "extracted": {"service_type": "", "suburb": "", "timeframe": "", "property_type": ""},
            "summary": "Lead is engaged."}
    if "gas" in msg and "smell" in msg:
        base.update(intent="emergency", action="handoff", reply="Please call us now on the office number. Turn the gas off at the meter if it's safe.", handoff_reason="gas smell")
    elif "real person" in msg or "call me" in msg:
        base.update(intent="human_request", action="reply", reply="No worries, I'll get someone to call you.")  # AI forgot handoff -> guardrail
    elif "how much" in msg or "price" in msg:
        base.update(intent="price_question", reply="It's usually about $6,500 for a 6.6kW system. Want to book?")
    elif "3am" in msg:
        base.update(intent="booking_request", action="book", slot_iso="2026-01-01T03:00:00+08:00", reply="Booked you in for 3am.")
    elif "works" in msg or "tuesday" in msg or "11" in msg:
        base.update(intent="slot_confirmed", action="book", slot_iso=slots[1] if len(slots) > 1 else "", reply="Done, you're booked in. See you then.")
    elif "wrong number" in msg:
        base.update(intent="wrong_number", action="close_lost", reply="Sorry about that, we'll update our records.")
    elif "not interested" in msg:
        base.update(intent="not_interested", action="close_lost", reply="No problem at all, thanks for letting us know.")
    elif "next year" in msg:
        base.update(intent="not_now", action="nurture", reply="All good. Mind if I check back in early next year?")
    elif "asdf" in msg:
        base.update(intent="other", confidence=0.3, reply="Sorry, could you say that again?")
    elif "interested" in msg or "yes" in msg:
        base.update(intent="interested", reply="Great. I have a couple of times free this week. Would " + (slots[0] if slots else "tomorrow") + " suit?")
    base["reply"] = base["reply"]
    return base


if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8099
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"mock server on :{port}", flush=True)
    srv.serve_forever()
