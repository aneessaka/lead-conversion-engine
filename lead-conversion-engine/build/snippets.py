"""JavaScript snippets shared by several workflows (used inside n8n Code nodes)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def prompt(name):
    return (ROOT / "prompts" / name).read_text()


# ---------------------------------------------------------------------------
# Normalise a GHL workflow "Webhook" action payload.
# GHL sends contact standard fields at the top level, location data under
# `location`, and our key/value pairs under `customData`. We read customData first
# and fall back to the standard fields so the engine keeps working if GHL changes
# the shape a little.
# ---------------------------------------------------------------------------
NORMALIZE_GHL = r"""
const raw = $input.first().json;
const b = raw.body || raw;
const cd = b.customData || b.custom_data || {};
const headers = raw.headers || {};
const pick = (...vals) => {
  for (const v of vals) {
    if (v !== undefined && v !== null && String(v).trim() !== '') return String(v).trim();
  }
  return '';
};
return [{
  json: {
    location_id: pick(cd.location_id, b.location_id, b.locationId, b.location && b.location.id),
    contact_id: pick(cd.contact_id, b.contact_id, b.contactId, b.contact && b.contact.id, b.id),
    secret: pick(cd.secret, b.secret, headers['x-lce-secret']),
    event: pick(cd.event, b.event, 'unknown'),
    message_body: pick(cd.message_body, b.message && b.message.body),
    reason: pick(cd.reason, b.reason),
    received_at: new Date().toISOString(),
  },
}];
"""

LOAD_CLIENT_SQL = """
SELECT $1::text AS requested,
       (SELECT jsonb_object_agg(key, value) FROM lce.settings) AS settings,
       (SELECT to_jsonb(c) FROM lce.clients c
         WHERE c.location_id = $1 OR c.client_slug = $1
         LIMIT 1) AS client
"""


def gate_js(require_contact=True, require_ai=False):
    return r"""
// Security + tenant gate. Every webhook must carry the client's secret.
const n = $('Normalize').first().json;
const row = $input.first().json;
const client = row.client || null;
const settings = row.settings || {};
const REQUIRE_CONTACT = %s;
const REQUIRE_AI = %s;
let reason = '';
if (!n.location_id) reason = 'missing location_id';
else if (!client) reason = 'unknown location_id';
else if (client.status !== 'active') reason = 'client status is ' + client.status;
else if (!n.secret || n.secret !== client.webhook_secret) reason = 'bad or missing secret';
else if (REQUIRE_CONTACT && !n.contact_id) reason = 'missing contact_id';
else if (REQUIRE_AI && !client.ai_enabled) reason = 'AI disabled for this client';
const ok = !reason;
const ctx = client ? {
  location_id: client.location_id,
  contact_id: n.contact_id,
  token: client.ghl_token,
  base: settings.ghl_api_base,
  ver: settings.ghl_version,
  ver_conv: settings.ghl_version_conversations,
  ver_cal: settings.ghl_version_calendars || settings.ghl_version_conversations,
  llm_base: settings.llm_api_base,
  model: client.ai_model || settings.default_model,
} : {};
return [{ json: { ok, reason, route: ok ? 0 : 1, ctx, client, settings, input: n } }];
""" % ("true" if require_contact else "false", "true" if require_ai else "false")


LOG_EVENT_SQL = """
INSERT INTO lce.events (location_id, contact_id, workflow, event_type, status, detail)
SELECT x.location_id, x.contact_id, x.workflow, x.event_type, x.status, x.detail
FROM jsonb_to_record($1::jsonb) AS x(location_id text, contact_id text, workflow text, event_type text, status text, detail jsonb)
RETURNING id
"""


def log_event_params(workflow, status_expr, detail_expr, gate="$('Gate').first().json"):
    return ("={{ [ JSON.stringify({ location_id: %s.input.location_id || null, contact_id: %s.input.contact_id || null, "
            "workflow: '%s', event_type: %s.input.event, status: %s, detail: %s }) ] }}"
            % (gate, gate, workflow, gate, status_expr, detail_expr))


LOG_DECISION_SQL = """
INSERT INTO lce.ai_decisions (location_id, contact_id, kind, inbound_text, intent, confidence, action, reply_text, guardrail, model, tokens_in, tokens_out, raw)
SELECT x.location_id, x.contact_id, x.kind, x.inbound_text, x.intent, x.confidence, x.action, x.reply_text, x.guardrail, x.model, x.tokens_in, x.tokens_out, x.raw
FROM jsonb_to_record($1::jsonb) AS x(location_id text, contact_id text, kind text, inbound_text text, intent text, confidence numeric,
     action text, reply_text text, guardrail text, model text, tokens_in int, tokens_out int, raw jsonb)
RETURNING id
"""

# Helpers every AI code node needs: custom field lookup, tool-call parsing, local time.
AI_HELPERS = r"""
const cfValue = (contact, map, key) => {
  const id = (map || {})[key];
  if (!id) return '';
  const f = (contact.customFields || []).find(x => x.id === id);
  if (!f) return '';
  const v = f.value ?? f.fieldValue ?? f.field_value ?? '';
  return Array.isArray(v) ? v.join(', ') : String(v);
};
const toolInput = (resp, name) => {
  const part = (resp.content || []).find(p => p.type === 'tool_use' && p.name === name);
  if (!part) throw new Error('Claude did not call ' + name + ': ' + JSON.stringify(resp).slice(0, 400));
  return part.input || {};
};
const fill = (tpl, vars) => tpl.replace(/{{(\w+)}}/g, (_, k) => (vars[k] === undefined || vars[k] === null || vars[k] === '') ? 'n/a' : String(vars[k]));
const localTime = (tz) => new Date().toLocaleString('en-AU', { timeZone: tz, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: 'numeric', minute: '2-digit' });
const fmtSlot = (iso, tz) => new Date(iso).toLocaleString('en-AU', { timeZone: tz, weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
const list = (a) => Array.isArray(a) ? a.join('; ') : (a || 'n/a');
"""

QUALIFY_TOOL = {
    "name": "record_qualification",
    "description": "Record the qualification result for this lead.",
    "input_schema": {
        "type": "object",
        "properties": {
            "score": {"type": "integer", "minimum": 0, "maximum": 100},
            "disqualified": {"type": "boolean"},
            "reasons": {"type": "array", "items": {"type": "string"}, "description": "2-4 short reasons for the score"},
            "service_type": {"type": "string"},
            "suburb": {"type": "string"},
            "timeframe": {"type": "string"},
            "property_type": {"type": "string"},
            "missing_info": {"type": "array", "items": {"type": "string"}},
            "first_question": {"type": "string"},
            "summary": {"type": "string"},
        },
        "required": ["score", "disqualified", "reasons", "service_type", "missing_info", "first_question", "summary"],
    },
}

REPLY_TOOL = {
    "name": "decide_next_step",
    "description": "Decide what to do with the lead's latest message and write the reply.",
    "input_schema": {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": [
                "interested", "question", "price_question", "booking_request", "slot_confirmed", "reschedule",
                "not_now", "not_interested", "wrong_number", "out_of_area", "opt_out", "complaint",
                "human_request", "emergency", "other"]},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "action": {"type": "string", "enum": ["reply", "book", "handoff", "nurture", "close_lost", "opt_out"]},
            "reply": {"type": "string", "description": "The message to send. Empty only for opt_out."},
            "slot_iso": {"type": "string", "description": "Exact slot_iso from the list when action is book, else empty."},
            "handoff_reason": {"type": "string"},
            "extracted": {
                "type": "object",
                "properties": {
                    "service_type": {"type": "string"},
                    "suburb": {"type": "string"},
                    "timeframe": {"type": "string"},
                    "property_type": {"type": "string"},
                },
            },
            "summary": {"type": "string"},
        },
        "required": ["intent", "confidence", "action", "reply", "summary"],
    },
}

NUDGE_TOOL = {
    "name": "write_nudge",
    "description": "Write the follow-up message, or skip if a follow-up is not appropriate.",
    "input_schema": {
        "type": "object",
        "properties": {
            "message": {"type": "string"},
            "skip": {"type": "boolean"},
            "skip_reason": {"type": "string"},
        },
        "required": ["message", "skip"],
    },
}

STAGE_KEYS = ["new_lead", "contacted", "engaged", "qualified", "booked", "no_show", "assessed", "quote_sent", "nurture"]
STAGE_NAMES = {
    "new_lead": "New Lead", "contacted": "Contacted", "engaged": "Engaged", "qualified": "Qualified",
    "booked": "Booked", "no_show": "No-Show", "assessed": "Assessed", "quote_sent": "Quote Sent", "nurture": "Nurture",
}
CUSTOM_FIELD_KEYS = [
    "lce_service_type", "lce_enquiry", "lce_timeframe", "lce_property_type", "lce_budget",
    "lce_ai_score", "lce_ai_tier", "lce_ai_summary", "lce_ai_last_intent", "lce_ai_last_reply_at",
    "lce_handoff_reason", "lce_source_detail", "lce_last_service", "lce_last_job_date", "lce_quote_value", "lce_campaign",
]

# Forward-only stage moves. The AI may move a lead forward, never backwards
# (a human moving a deal to Quote Sent must not be undone by an AI reply).
PLAN_OPPORTUNITY = r"""
const d = $('Decision').first().json;
const g = $('Gate').first().json;
const order = %s;
const stageMap = g.client.stage_map || {};
const idToKey = Object.fromEntries(Object.entries(stageMap).map(([k, v]) => [v, k]));
const opps = ($input.first().json.opportunities || []).filter(o => (o.status || 'open') === 'open');
const opp = opps[0];
let route = 2, body = {}, note = '';
if (opp) {
  const currentKey = idToKey[opp.pipelineStageId] || '';
  const ci = order.indexOf(currentKey);
  const ti = d.stage_target ? order.indexOf(d.stage_target) : -1;
  if (d.opp_status) {
    body = { status: d.opp_status };
    route = 0; note = 'status -> ' + d.opp_status;
  } else if (d.stage_target === 'nurture' || d.stage_target === 'booked') {
    if (currentKey !== d.stage_target) { body = { pipelineStageId: stageMap[d.stage_target] }; route = 0; note = currentKey + ' -> ' + d.stage_target; }
  } else if (ti > ci || (currentKey === 'nurture' && d.stage_target) || (currentKey === 'no_show' && d.stage_target === 'engaged')) {
    body = { pipelineStageId: stageMap[d.stage_target] }; route = 0; note = currentKey + ' -> ' + d.stage_target;
  } else {
    note = 'no move (' + currentKey + ' is at or past ' + d.stage_target + ')';
  }
} else if (d.stage_target && !d.opp_status && g.client.pipeline_id) {
  route = 1; note = 'create at ' + d.stage_target;
  body = {
    pipelineId: g.client.pipeline_id,
    locationId: g.ctx.location_id,
    contactId: g.ctx.contact_id,
    pipelineStageId: stageMap[d.stage_target],
    status: 'open',
    name: (d.contact_name || 'Lead') + ' - ' + (d.service_type || g.client.business_name),
  };
}
return [{ json: { route, opportunity_id: opp ? opp.id : null, body, note } }];
""" % json.dumps(STAGE_KEYS)
