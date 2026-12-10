"""Generate the LCE n8n workflows into n8n/workflows/*.json

    python build/build_workflows.py
"""
import json
from pathlib import Path

from lib import WF, CTX, GATE, js_str
from snippets import (NORMALIZE_GHL, LOAD_CLIENT_SQL, gate_js, LOG_EVENT_SQL, log_event_params, LOG_DECISION_SQL,
                      AI_HELPERS, QUALIFY_TOOL, REPLY_TOOL, NUDGE_TOOL, STAGE_KEYS, STAGE_NAMES, CUSTOM_FIELD_KEYS,
                      PLAN_OPPORTUNITY, prompt)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "n8n" / "workflows"


def P(x, y):
    return (x * 240, y * 200)


def gate_block(w, trigger_name, wf_label, require_contact=True, require_ai=False, x0=0):
    """Webhook -> Normalize -> Load Client -> Gate -> Allowed? (0 continue, 1 log rejected)."""
    w.code("Normalize", P(x0 + 1, 0), NORMALIZE_GHL)
    w.pg("Load Client", P(x0 + 2, 0), LOAD_CLIENT_SQL, "={{ [ $json.location_id ] }}")
    w.code("Gate", P(x0 + 3, 0), gate_js(require_contact, require_ai))
    w.switch("Allowed?", P(x0 + 4, 0), "={{ $json.route }}", 2)
    w.pg("Log Rejected", P(x0 + 5, 1.5), LOG_EVENT_SQL,
         log_event_params(wf_label, "'rejected'", "{ reason: $('Gate').first().json.reason }"))
    w.chain(trigger_name, "Normalize", "Load Client", "Gate", "Allowed?")
    w.link("Allowed?", "Log Rejected", out=1)


# =============================================================================
# LCE-01  Lead Intake API
# =============================================================================
INTAKE_NORMALIZE = r"""
// Accepts leads from any source (website form, Facebook/Google lead ads via Zapier/Make,
// landing pages, call tracking) and maps common field names to one clean shape.
const raw = $input.first().json;
const b = raw.body || {};
const h = raw.headers || {};
const q = raw.query || {};
const get = (...keys) => {
  for (const k of keys) {
    const v = b[k] ?? q[k];
    if (v !== undefined && v !== null && String(v).trim() !== '') return String(v).trim();
  }
  return '';
};
let first = get('first_name', 'firstName', 'fname', 'given_name');
let last = get('last_name', 'lastName', 'lname', 'family_name', 'surname');
const full = get('full_name', 'fullName', 'name');
if (!first && full) { const parts = full.split(/\s+/); first = parts.shift(); last = last || parts.join(' '); }
return [{ json: {
  client_ref: get('location_id', 'locationId', 'client', 'client_slug'),
  key: String(h['x-lce-key'] || b.key || q.key || ''),
  lead: {
    first_name: first, last_name: last,
    phone: get('phone', 'mobile', 'phone_number', 'phoneNumber', 'mobile_number'),
    email: get('email', 'email_address', 'emailAddress').toLowerCase(),
    suburb: get('suburb', 'city', 'town'),
    postcode: get('postcode', 'post_code', 'postal_code', 'postalCode', 'zip'),
    state: get('state', 'region'),
    address: get('address', 'address1', 'street_address'),
    service: get('service', 'service_type', 'serviceType', 'interest', 'product'),
    enquiry: get('message', 'enquiry', 'inquiry', 'comments', 'notes', 'details', 'description'),
    timeframe: get('timeframe', 'when', 'timeline', 'urgency'),
    property_type: get('property_type', 'propertyType', 'owner_or_renter', 'ownership'),
    budget: get('budget', 'monthly_bill', 'power_bill'),
    source: get('source', 'utm_source', 'platform', 'lead_source') || 'api',
    source_detail: get('source_detail', 'campaign', 'utm_campaign', 'ad_name', 'form_name'),
  },
} }];
"""

INTAKE_GATE = r"""
const n = $('Normalize Lead').first().json;
const row = $input.first().json;
const client = row.client; const settings = row.settings || {};
const L = n.lead;
const normAU = (p) => {
  if (!p) return '';
  let s = String(p).replace(/[^\d+]/g, '');
  if (s.startsWith('+')) return s;
  if (s.startsWith('0061')) return '+' + s.slice(2);
  if (s.startsWith('61') && s.length === 11) return '+' + s;
  if (s.startsWith('0') && s.length === 10) return '+61' + s.slice(1);
  if (s.startsWith('4') && s.length === 9) return '+61' + s;
  return s.length >= 8 ? s : '';
};
const phone = normAU(L.phone);
const emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(L.email);
let error = '';
if (!n.client_ref) error = 'location_id (or client slug) is required';
else if (!client) error = 'unknown client';
else if (client.status !== 'active') error = 'client is not active';
else if (!n.key || n.key !== client.webhook_secret) error = 'invalid x-lce-key';
else if (!phone && !emailOk) error = 'a valid phone or email is required';
if (error) return [{ json: { route: 1, status_code: error === 'invalid x-lce-key' ? 401 : 400, response: { ok: false, error } } }];
const map = client.custom_field_map || {};
const VK = settings.ghl_cf_value_key || 'field_value';
const cf = [];
const add = (k, v) => { if (map[k] && v) cf.push({ id: map[k], [VK]: String(v).slice(0, 2000) }); };
add('lce_service_type', L.service); add('lce_enquiry', L.enquiry); add('lce_timeframe', L.timeframe);
add('lce_property_type', L.property_type); add('lce_budget', L.budget); add('lce_source_detail', L.source_detail);
add('lce_campaign', 'speed_to_lead');
const upsert = { locationId: client.location_id, firstName: L.first_name || undefined, lastName: L.last_name || undefined,
  phone: phone || undefined, email: emailOk ? L.email : undefined, address1: L.address || undefined, city: L.suburb || undefined,
  postalCode: L.postcode || undefined, state: L.state || undefined, country: 'AU', source: 'LCE ' + L.source, customFields: cf };
const srcTag = 'lce-src-' + L.source.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 30);
const ctx = { location_id: client.location_id, token: client.ghl_token, base: settings.ghl_api_base, ver: settings.ghl_version };
return [{ json: { route: 0, ctx, upsert, tags: ['lce-new-lead', srcTag], client_slug: client.client_slug } }];
"""


def build_intake():
    w = WF("LCE01leadIntake0", "LCE-01 Lead Intake API",
           "Receives leads from any external source, cleans them, upserts the contact in the right GHL sub-account and tags it lce-new-lead so GHL speed-to-lead fires.")
    w.webhook("Lead Intake Webhook", "lce/intake", P(0, 0), response="responseNode")
    w.code("Normalize Lead", P(1, 0), INTAKE_NORMALIZE)
    w.pg("Load Client", P(2, 0), LOAD_CLIENT_SQL, "={{ [ $json.client_ref ] }}")
    w.code("Validate Lead", P(3, 0), INTAKE_GATE)
    w.switch("Valid?", P(4, 0), "={{ $json.route }}", 2)
    ctx = "$('Validate Lead').first().json.ctx"
    w.ghl("GHL Upsert Contact", P(5, 0), "POST", "/contacts/upsert",
          body="={{ JSON.stringify($('Validate Lead').first().json.upsert) }}", ctx=ctx)
    w.ghl("GHL Add Tags", P(6, 0), "POST", "/contacts/{{ $json.contact.id }}/tags",
          body="={{ JSON.stringify({ tags: $('Validate Lead').first().json.tags }) }}", ctx=ctx)
    w.code("Result", P(7, 0), r"""
const up = $('GHL Upsert Contact').first().json;
const v = $('Validate Lead').first().json;
return [{ json: { status_code: 200, response: { ok: true, client: v.client_slug, contact_id: up.contact.id, is_new: up.new === true } } }];
""")
    w.pg("Log Intake", P(8, 0), LOG_EVENT_SQL,
         "={{ [ JSON.stringify({ location_id: $('Validate Lead').first().json.ctx.location_id, contact_id: $json.response.contact_id, workflow: 'LCE-01', event_type: 'intake', status: 'ok', detail: $json.response }) ] }}")
    w.respond("Respond OK", P(9, 0), "={{ JSON.stringify($('Result').first().json.response) }}", "={{ 200 }}")
    w.respond("Respond Error", P(5, 1.5), "={{ JSON.stringify($json.response) }}")
    w.chain("Lead Intake Webhook", "Normalize Lead", "Load Client", "Validate Lead", "Valid?", "GHL Upsert Contact",
            "GHL Add Tags", "Result", "Log Intake", "Respond OK")
    w.link("Valid?", "Respond Error", out=1)
    w.sticky(P(0, -1.6), """## LCE-01 Lead Intake API
POST `/webhook/lce/intake` with header `x-lce-key: <client webhook secret>`.
Body: `location_id` (or `client` slug), `first_name`, `last_name`, `phone`, `email`, `suburb`, `postcode`, `service`, `message`, `timeframe`, `property_type`, `source`, `source_detail`.
Phones are normalised to +61. The contact gets tag **lce-new-lead** which starts GHL workflow **WF01 Speed to Lead**.""", w=720, h=200)
    return w


# =============================================================================
# LCE-02  AI Lead Qualification
# =============================================================================
QUALIFY_BUILD = AI_HELPERS + r"""
const g = $('Gate').first().json;
const c = g.client;
const contact = $input.first().json.contact || {};
const map = c.custom_field_map || {};
const q = c.qualification_rules || {};
const SYSTEM = __SYSTEM__;
const system = fill(SYSTEM, {
  business_name: c.business_name, industry: c.industry, service_area: c.service_area,
  business_context: c.business_context, ideal_lead: q.ideal_lead, hot_signals: list(q.hot_signals),
  disqualifiers: list(q.disqualifiers), required_info: list(q.required_info),
});
// Data minimisation: the model never sees the phone number or email address.
const lead = [
  'First name: ' + (contact.firstName || 'unknown'),
  'Suburb / city: ' + [contact.city, contact.state, contact.postalCode].filter(Boolean).join(' '),
  'Source: ' + [contact.source, cfValue(contact, map, 'lce_source_detail')].filter(Boolean).join(' / '),
  'Service wanted: ' + cfValue(contact, map, 'lce_service_type'),
  'Enquiry text: ' + cfValue(contact, map, 'lce_enquiry'),
  'Timeframe: ' + cfValue(contact, map, 'lce_timeframe'),
  'Owner / renter / property: ' + cfValue(contact, map, 'lce_property_type'),
  'Budget / bills: ' + cfValue(contact, map, 'lce_budget'),
  'Has phone: ' + (contact.phone ? 'yes' : 'no') + ', has email: ' + (contact.email ? 'yes' : 'no'),
].join('\n');
const request = {
  model: g.ctx.model,
  max_tokens: 1024,
  system,
  tools: [__TOOL__],
  tool_choice: { type: 'tool', name: 'record_qualification' },
  messages: [{ role: 'user', content: 'NEW ENQUIRY\n' + lead }],
};
return [{ json: { request, lead } }];
"""

QUALIFY_DECISION = AI_HELPERS + r"""
// The model suggests a score. The tier thresholds are ours, not the model's.
const g = $('Gate').first().json;
const c = g.client;
const resp = $input.first().json;
const r = toolInput(resp, 'record_qualification');
const contact = $('GHL Get Contact').first().json.contact || {};
const map = c.custom_field_map || {};
const score = Math.max(0, Math.min(100, Math.round(Number(r.score) || 0)));
const tier = r.disqualified ? 'disqualified' : score >= 75 ? 'hot' : score >= 45 ? 'warm' : 'cold';
const VK = g.settings.ghl_cf_value_key || 'field_value';
const fields = [];
const set = (k, v) => { if (map[k] && v !== undefined && v !== null && String(v).trim() !== '') fields.push({ id: map[k], [VK]: String(v).slice(0, 2000) }); };
const fillBlank = (k, v) => { if (!cfValue(contact, map, k) && v && !/^(unknown|n\/a)$/i.test(v)) set(k, v); };
set('lce_ai_score', score);
set('lce_ai_tier', tier);
set('lce_ai_summary', r.summary + (r.missing_info && r.missing_info.length ? ' Missing: ' + r.missing_info.join(', ') + '.' : ''));
fillBlank('lce_service_type', r.service_type);
fillBlank('lce_timeframe', r.timeframe);
fillBlank('lce_property_type', r.property_type);
const tags_add = ['lce-ai-' + (tier === 'disqualified' ? 'disq' : tier)];
const stage_target = (tier === 'hot' || tier === 'warm') && (!r.missing_info || r.missing_info.length === 0) ? 'qualified' : 'contacted';
return [{ json: {
  score, tier, fields, tags_add, stage_target, opp_status: null,
  contact_name: [contact.firstName, contact.lastName].filter(Boolean).join(' '),
  service_type: cfValue(contact, map, 'lce_service_type') || r.service_type,
  result: r,
  log: {
    location_id: g.ctx.location_id, contact_id: g.ctx.contact_id, kind: 'qualify',
    inbound_text: $('Build Qualification Request').first().json.lead,
    intent: tier, confidence: score / 100, action: 'score', reply_text: r.first_question, guardrail: null,
    model: resp.model || g.ctx.model, tokens_in: (resp.usage || {}).input_tokens || null, tokens_out: (resp.usage || {}).output_tokens || null,
    raw: r,
  },
} }];
"""


def build_qualify():
    w = WF("LCE02qualify0000", "LCE-02 AI Lead Qualification",
           "Called by GHL WF01 for every new lead. Claude scores the lead, the engine writes score/tier/summary to the contact, tags it and moves the opportunity.")
    w.webhook("GHL New Lead", "lce/new-lead", P(0, 0))
    gate_block(w, "GHL New Lead", "LCE-02", require_contact=True, require_ai=True)
    w.ghl("GHL Get Contact", P(5, 0), "GET", "/contacts/{{ " + CTX + ".contact_id }}")
    w.code("Build Qualification Request", P(6, 0),
           QUALIFY_BUILD.replace("__SYSTEM__", js_str(prompt("qualify_system.md"))).replace("__TOOL__", json.dumps(QUALIFY_TOOL)))
    w.claude("Claude Qualify", P(7, 0))
    w.code("Decision", P(8, 0), QUALIFY_DECISION)
    w.ghl("GHL Update Fields", P(9, 0), "PUT", "/contacts/{{ " + CTX + ".contact_id }}",
          body="={{ JSON.stringify({ customFields: $('Decision').first().json.fields }) }}")
    w.ghl("GHL Add Tags", P(10, 0), "POST", "/contacts/{{ " + CTX + ".contact_id }}/tags",
          body="={{ JSON.stringify({ tags: $('Decision').first().json.tags_add }) }}")
    w.ghl("GHL Find Opportunity", P(11, 0), "GET",
          "/opportunities/search?location_id={{ " + CTX + ".location_id }}&contact_id={{ " + CTX + ".contact_id }}&pipeline_id={{ " + GATE + ".client.pipeline_id }}&status=open")
    w.code("Plan Opportunity", P(12, 0), PLAN_OPPORTUNITY)
    w.switch("Opportunity Action", P(13, 0), "={{ $json.route }}", 3)
    w.ghl("GHL Update Opportunity", P(14, -0.8), "PUT", "/opportunities/{{ $json.opportunity_id }}",
          body="={{ JSON.stringify($json.body) }}")
    w.ghl("GHL Create Opportunity", P(14, 0.8), "POST", "/opportunities/", body="={{ JSON.stringify($json.body) }}")
    w.pg("Log Decision", P(15, 0), LOG_DECISION_SQL, "={{ [ JSON.stringify($('Decision').first().json.log) ] }}")
    w.chain("Allowed?", "GHL Get Contact", "Build Qualification Request", "Claude Qualify", "Decision",
            "GHL Update Fields", "GHL Add Tags", "GHL Find Opportunity", "Plan Opportunity", "Opportunity Action")
    w.link("Opportunity Action", "GHL Update Opportunity", out=0)
    w.link("Opportunity Action", "GHL Create Opportunity", out=1)
    w.link("Opportunity Action", "Log Decision", out=2)
    w.link("GHL Update Opportunity", "Log Decision")
    w.link("GHL Create Opportunity", "Log Decision")
    w.sticky(P(0, -1.8), """## LCE-02 AI Lead Qualification
Trigger: GHL **WF01 Speed to Lead** webhook -> `/webhook/lce/new-lead` (custom data: event, location_id, contact_id, secret).
1. Gate checks the client and secret.
2. Claude (tool call `record_qualification`) scores 0-100. Tier thresholds are fixed in code: hot >= 75, warm >= 45.
3. Writes LCE AI Score / Tier / Summary, adds tag `lce-ai-hot|warm|cold|disq` (hot triggers **WF09** sales alert).
4. Moves the opportunity forward only (Qualified when nothing is missing).""", w=760, h=240)
    return w


# =============================================================================
# LCE-03  AI Reply Handler
# =============================================================================
PICK_CONVERSATION = r"""
const convs = ($input.first().json.conversations || []).slice()
  .sort((a, b) => (b.lastMessageDate || 0) - (a.lastMessageDate || 0));
const conv = convs[0];
return [{ json: { route: conv ? 0 : 1, conversation_id: conv ? conv.id : null, skip_reason: conv ? '' : 'no conversation found' } }];
"""

PRE_CHECKS = r"""
// Decide whether the AI should answer at all, before spending tokens.
const g = $('Gate').first().json;
const c = g.client;
const s = g.settings;
const contact = $('GHL Get Contact').first().json.contact || {};
const raw = $input.first().json;
const all = (raw.messages && Array.isArray(raw.messages.messages)) ? raw.messages.messages : (Array.isArray(raw.messages) ? raw.messages : []);
const typeOf = (m) => String(m.messageType || '').replace(/^TYPE_/, '').toUpperCase();
const isText = (m) => !/^ACTIVITY/.test(typeOf(m)) && typeof m.body === 'string' && m.body.trim() !== '';
// GHL returns newest first. Sort oldest first; for equal timestamps keep GHL's order.
const msgs = all.map((m, i) => Object.assign({}, m, { _i: i })).filter(isText)
  .sort((a, b) => (new Date(a.dateAdded) - new Date(b.dateAdded)) || (b._i - a._i));
const inbound = msgs.filter((m) => m.direction === 'inbound');
const latest = inbound[inbound.length - 1];
const aiCount = Number($('Count AI Replies').first().json.n || 0);
const tags = (contact.tags || []).map((t) => String(t).toLowerCase());
let skip = '';
if (!latest) skip = 'no inbound message found';
else if (contact.dnd === true) skip = 'contact is DND';
else if (tags.includes('lce-opted-out')) skip = 'contact opted out';
else if (tags.includes('lce-ai-paused') || tags.includes('lce-handoff')) skip = 'AI paused, a person owns this lead';
else if (msgs.slice(msgs.indexOf(latest) + 1).some((m) => m.direction === 'outbound')) skip = 'already answered after the latest inbound message';
const text = latest ? latest.body.trim() : '';
const OPT_OUT = /^\s*(stop|stop all|stopall|unsubscribe|unsub|cancel|end|quit|opt[\s-]?out|remove me)\s*[.!]*\s*$/i;
let next = 'ai';
if (OPT_OUT.test(text)) next = 'optout';
else if (aiCount >= Number(s.max_ai_replies_24h || 8)) next = 'handoff_direct';
// Reply on the channel the lead used. Pattern match, so TYPE_LIVE_CHAT / TYPE_WEBCHAT / TYPE_EMAIL etc. all work.
const channelOf = (t) => /WHATSAPP/.test(t) ? 'WhatsApp' : /INSTAGRAM|^IG$/.test(t) ? 'IG' : /FACEBOOK|MESSENGER|^FB$/.test(t) ? 'FB'
  : /CHAT/.test(t) ? 'Live_Chat' : /MAIL/.test(t) ? 'Email' : /SMS/.test(t) ? 'SMS' : null;
const channel = (latest && channelOf(typeOf(latest))) || c.default_channel || 'SMS';
const when = (d) => new Date(d).toLocaleString('en-AU', { timeZone: c.timezone, day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
const transcript = msgs.slice(-20).map((m) => (m.direction === 'inbound' ? 'LEAD' : 'US') + ' [' + typeOf(m) + ', ' + when(m.dateAdded) + ']: ' + m.body.trim().replace(/\s+/g, ' ').slice(0, 600)).join('\n');
let campaign = 'New enquiry. They contacted us and received our first follow-up.';
if (tags.includes('lce-dbr')) campaign = 'Reactivation campaign. This is a past customer or an old enquiry we re-contacted. They are replying to that message. Be relaxed, mention their past enquiry if known, and offer a fresh assessment.';
if (tags.includes('lce-quote-sent')) campaign = 'We have already sent them a written quote. Answer questions. Anything about changing the quote goes to a person.';
if (tags.includes('lce-no-show')) campaign = 'They missed their booked appointment. Be understanding, no guilt, and help them rebook.';
return [{ json: {
  route: skip ? 1 : 0, skip_reason: skip, next,
  latest_message_id: latest ? latest.id : null, latest_text: text, channel, transcript, tags,
  ai_count: aiCount, campaign, first_name: contact.firstName || '',
  contact_name: [contact.firstName, contact.lastName].filter(Boolean).join(' '),
} }];
"""

CLAIM_SQL = """
WITH ins AS (
  INSERT INTO lce.processed_messages (location_id, message_id, contact_id)
  VALUES ($1, $2, $3)
  ON CONFLICT DO NOTHING
  RETURNING 1
)
SELECT (SELECT count(*) FROM ins) > 0 AS claimed
"""

OPTOUT_DECISION = r"""
return [{ json: { action: 'opt_out', intent: 'opt_out', confidence: 1, reply_text: '', guardrail: 'keyword_opt_out',
  handoff_reason: '', summary: 'Lead opted out by keyword.', extracted: {}, model: null, usage: {} } }];
"""

DIRECT_HANDOFF = r"""
const p = $('Pre-checks').first().json;
const owner = $('Gate').first().json.client.owner_name || 'the team';
return [{ json: { action: 'handoff', intent: 'other', confidence: 1,
  reply_text: 'Thanks' + (p.first_name ? ' ' + p.first_name : '') + '. I\'ll get ' + owner + ' to give you a call shortly.',
  guardrail: 'max_ai_replies', handoff_reason: 'AI reply limit reached in 24h', summary: 'Long conversation, handed to a person.',
  extracted: {}, model: null, usage: {} } }];
"""

REPLY_BUILD = AI_HELPERS + r"""
const g = $('Gate').first().json;
const c = g.client;
const p = $('Pre-checks').first().json;
const contact = $('GHL Get Contact').first().json.contact || {};
const map = c.custom_field_map || {};
const q = c.qualification_rules || {};
const tz = c.timezone;
// Offer at most 6 real free slots: first slot of the day + one 3h+ later, for the next days that have room.
let slots = [];
let r = null;
try { r = $('GHL Free Slots').first().json; } catch (e) { r = null; }
if (r) {
  const days = Object.keys(r).filter((k) => /^\d{4}-\d{2}-\d{2}$/.test(k)).sort();
  for (const day of days) {
    const ds = (r[day] && r[day].slots) || [];
    if (!ds.length) continue;
    const first = ds[0];
    const later = ds.find((x) => new Date(x) - new Date(first) >= 3 * 3600 * 1000);
    slots.push(first);
    if (later) slots.push(later);
    if (slots.length >= 6) break;
  }
}
slots = slots.slice(0, 6).map((iso) => ({ iso, label: fmtSlot(iso, tz) }));
const slotsBlock = slots.length
  ? slots.map((s) => '- ' + s.label + '  | slot_iso=' + s.iso).join('\n')
  : 'No times available to offer right now. Offer the booking link instead.';
const labels = { SMS: 'SMS', Email: 'email', Live_Chat: 'website chat', FB: 'Facebook Messenger', IG: 'Instagram DM', WhatsApp: 'WhatsApp' };
const lengthRule = p.channel === 'Email'
  ? 'Email: under 120 words, short paragraphs, sign off with your first name.'
  : 'Keep every reply under 300 characters: 1 to 3 short sentences. No sign-off.';
const priceRule = q.allow_price_quotes
  ? 'You may repeat price ranges only if they are written in BUSINESS KNOWLEDGE.'
  : 'If asked about price, say it depends on the job and ' + (c.owner_name || 'the team') + ' confirms exact figures in writing, then offer to book.';
const profile = [
  'First name: ' + (contact.firstName || 'unknown'),
  'Suburb: ' + [contact.city, contact.postalCode].filter(Boolean).join(' '),
  'Service wanted: ' + cfValue(contact, map, 'lce_service_type'),
  'Original enquiry: ' + cfValue(contact, map, 'lce_enquiry'),
  'Timeframe: ' + cfValue(contact, map, 'lce_timeframe'),
  'Owner / renter / property: ' + cfValue(contact, map, 'lce_property_type'),
  'Lead score: ' + cfValue(contact, map, 'lce_ai_score') + ' (' + cfValue(contact, map, 'lce_ai_tier') + ')',
  'Past service (if a past customer): ' + [cfValue(contact, map, 'lce_last_service'), cfValue(contact, map, 'lce_last_job_date')].filter(Boolean).join(', '),
].join('\n');
const SYSTEM = __SYSTEM__;
const system = fill(SYSTEM, {
  agent_name: c.ai_agent_name, business_name: c.business_name, industry: c.industry,
  channel_label: labels[p.channel] || 'SMS', booking_noun: q.booking_noun || 'a free assessment',
  local_time: localTime(tz), timezone: tz, business_hours: c.business_hours,
  owner_name: c.owner_name || 'the team', business_phone: c.business_phone || 'our office',
  campaign_context: p.campaign, service_area: c.service_area, business_context: c.business_context,
  required_info: list(q.required_info), lead_profile: profile, slots_block: slotsBlock,
  length_rule: lengthRule, price_rule: priceRule, booking_link: c.booking_link || 'the booking page',
  handoff_rules: c.handoff_rules || '',
});
const user = 'CONVERSATION SO FAR (oldest first)\n' + (p.transcript || '(none)') +
  '\n\nLATEST MESSAGE FROM LEAD (reply to this)\n' + p.latest_text + '\n';
const request = {
  model: g.ctx.model,
  max_tokens: 1024,
  system,
  tools: [__TOOL__],
  tool_choice: { type: 'tool', name: 'decide_next_step' },
  messages: [{ role: 'user', content: user }],
};
return [{ json: { request, slots } }];
"""

GUARDRAILS = AI_HELPERS + r"""
// Code-level guardrails. The model proposes, these rules decide.
const g = $('Gate').first().json;
const c = g.client;
const p = $('Pre-checks').first().json;
const built = $('Build Reply Request').first().json;
const resp = $input.first().json;
const d = toolInput(resp, 'decide_next_step');
const q = c.qualification_rules || {};
const owner = c.owner_name || 'the team';
const holding = () => 'Thanks' + (p.first_name ? ' ' + p.first_name : '') + '. I\'ll get ' + owner + ' to give you a call shortly.';
let action = d.action || 'reply';
let reply = String(d.reply || '').trim();
let guardrail = null;
let handoff_reason = d.handoff_reason || '';
const intent = d.intent || 'other';
const conf = Number(d.confidence ?? 0);
const minConf = Number(q.min_confidence ?? 0.55);
const offered = (built.slots || []).map((s) => s.iso);
// Match the model's slot by time, not by string, so small formatting slips don't break a booking.
const cleanIso = String(d.slot_iso || '').trim().replace(/[^0-9T:+\-.Z]/g, '');
const slotMatch = cleanIso ? (built.slots || []).find((s) => new Date(s.iso).getTime() === new Date(cleanIso).getTime()) : null;

// 1. These intents always go to a person.
if (['complaint', 'human_request', 'emergency'].includes(intent) && !['handoff', 'opt_out'].includes(action)) {
  guardrail = 'forced_handoff_' + intent; action = 'handoff'; handoff_reason = handoff_reason || intent;
}
// 2. Low confidence -> a person, with a holding message.
if (!['handoff', 'opt_out'].includes(action) && conf < minConf) {
  guardrail = 'low_confidence'; action = 'handoff'; handoff_reason = 'AI unsure (confidence ' + conf + ')'; reply = holding();
}
// 3. Bookings only for a slot we actually offered.
if (action === 'book' && !slotMatch) {
  guardrail = 'invalid_slot'; action = 'reply';
  reply = offered.length
    ? 'Sorry, that time isn\'t available. I can do ' + offered.slice(0, 2).map((x) => fmtSlot(x, c.timezone)).join(' or ') + '. Which suits?'
    : 'You can pick a time that suits you here: ' + (c.booking_link || '');
}
// 4. No prices unless the client allows it.
if (!q.allow_price_quotes && /(\$\s?\d)|(\d+\s?(dollars|bucks)\b)|(\bAUD\b)/i.test(reply)) {
  guardrail = 'price_blocked';
  reply = 'Pricing depends on the details of your job, so ' + owner + ' will confirm exact figures in writing. Would you like me to find a time for ' + (q.booking_noun || 'a quick assessment') + '?';
  if (action === 'book') action = 'reply';
}
// 5. Opt-out never gets a reply.
if (action === 'opt_out') reply = '';
// 6. Every other action needs a message.
if (action !== 'opt_out' && !reply) {
  if (action === 'handoff') reply = holding();
  else { guardrail = 'empty_reply'; action = 'handoff'; handoff_reason = 'AI returned no reply'; reply = holding(); }
}
// 7. Length limit per channel (cut at a sentence end).
const max = p.channel === 'Email' ? 1200 : 320;
if (reply.length > max) {
  const cut = reply.slice(0, max);
  const end = Math.max(cut.lastIndexOf('. '), cut.lastIndexOf('? '), cut.lastIndexOf('! '));
  reply = end > 60 ? cut.slice(0, end + 1) : cut.slice(0, max - 3) + '...';
  guardrail = guardrail || 'trimmed';
}
return [{ json: {
  action, intent, confidence: conf, reply_text: reply, guardrail, handoff_reason,
  summary: d.summary || '', extracted: d.extracted || {}, slot_iso: action === 'book' && slotMatch ? slotMatch.iso : '',
  model: resp.model || g.ctx.model, usage: resp.usage || {}, ai_raw: d,
} }];
"""

BOOKING_RESULT = r"""
const d = $('Guardrails').first().json;
const c = $('Gate').first().json.client;
const res = $input.first().json;
const ok = res.statusCode >= 200 && res.statusCode < 300 && res.body && res.body.id;
if (ok) return [{ json: { ...d, appointment_id: res.body.id } }];
return [{ json: { ...d, action: 'reply', guardrail: 'booking_failed',
  reply_text: 'Sorry, I couldn\'t lock that time in. You can grab a spot here: ' + (c.booking_link || '') + ' or reply with another time that suits.',
  booking_error: JSON.stringify(res.body || {}).slice(0, 300) } }];
"""

DECISION = AI_HELPERS + r"""
// Canonical decision. Everything after this node reads from here.
const core = $input.first().json;
const g = $('Gate').first().json;
const c = g.client;
const p = $('Pre-checks').first().json;
const contact = $('GHL Get Contact').first().json.contact || {};
const map = c.custom_field_map || {};
const VK = g.settings.ghl_cf_value_key || 'field_value';
const fields = [];
const set = (k, v) => { if (map[k] && v !== undefined && v !== null && String(v).trim() !== '') fields.push({ id: map[k], [VK]: String(v).slice(0, 2000) }); };
const fillBlank = (k, v) => { if (!cfValue(contact, map, k) && v && !/^(unknown|n\/a)$/i.test(v)) set(k, v); };
set('lce_ai_last_intent', core.intent);
set('lce_ai_last_reply_at', new Date().toISOString());
set('lce_ai_summary', core.summary);
if (core.action === 'handoff') set('lce_handoff_reason', core.handoff_reason || core.intent);
const ex = core.extracted || {};
fillBlank('lce_service_type', ex.service_type);
fillBlank('lce_timeframe', ex.timeframe);
fillBlank('lce_property_type', ex.property_type);
const contact_update = { customFields: fields };
if (ex.suburb && !contact.city) contact_update.city = ex.suburb;
if (core.action === 'opt_out') contact_update.dnd = true;

let stage_target = null, opp_status = null;
const tags_add = [], tags_remove = [];
switch (core.action) {
  case 'reply': stage_target = 'engaged'; break;
  case 'book': stage_target = 'booked'; tags_add.push('lce-booked'); tags_remove.push('lce-no-show', 'lce-nurture'); break;
  case 'handoff': stage_target = 'engaged'; tags_add.push('lce-handoff', 'lce-ai-paused'); break;
  case 'nurture': stage_target = 'nurture'; tags_add.push('lce-nurture'); break;
  case 'close_lost': opp_status = 'lost'; tags_add.push('lce-not-interested'); break;
  case 'opt_out': opp_status = 'lost'; tags_add.push('lce-opted-out', 'lce-ai-paused'); break;
}
if (p.tags.includes('lce-dbr') && ['reply', 'book', 'handoff'].includes(core.action)) tags_add.push('lce-dbr-replied');
if (['reply', 'book', 'handoff'].includes(core.action)) tags_remove.push('lce-nurture');

const send_body = { type: p.channel, contactId: g.ctx.contact_id, message: core.reply_text };
if (p.channel === 'Email') {
  const esc = (t) => t.replace(/[<>&]/g, (ch) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;' }[ch]));
  send_body.subject = 'Re: your enquiry with ' + c.business_name;
  send_body.html = core.reply_text.split('\n').filter(Boolean).map((l) => '<p>' + esc(l) + '</p>').join('');
}
const note_body = [
  'AI HANDOFF (' + (core.handoff_reason || core.intent) + ')',
  'Summary: ' + (core.summary || ''),
  'Last message from lead: "' + p.latest_text + '"',
  core.reply_text ? 'AI replied: "' + core.reply_text + '"' : 'AI did not reply.',
  'AI is paused for this contact. Remove tag lce-ai-paused (and lce-handoff) to switch it back on.',
].join('\n');
const task_body = {
  title: ('Call ' + (p.contact_name || 'lead') + ' - ' + (core.handoff_reason || 'AI handoff')).slice(0, 120),
  body: core.summary || '',
  dueDate: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
  completed: false,
};
if (c.handoff_user_id) task_body.assignedTo = c.handoff_user_id;
const uniq = (a) => [...new Set(a)];
const usage = core.usage || {};
return [{ json: {
  ...core,
  stage_target, opp_status,
  tags_add: uniq(tags_add),
  tags_remove: uniq(tags_remove).filter((t) => p.tags.includes(t) && !tags_add.includes(t)),
  contact_update, send_body, note_body, task_body,
  contact_name: p.contact_name, service_type: cfValue(contact, map, 'lce_service_type'),
  log: {
    location_id: g.ctx.location_id, contact_id: g.ctx.contact_id, kind: 'reply', inbound_text: p.latest_text,
    intent: core.intent, confidence: core.confidence, action: core.action, reply_text: core.reply_text,
    guardrail: core.guardrail || null, model: core.model || null,
    tokens_in: usage.input_tokens || null, tokens_out: usage.output_tokens || null,
    raw: { summary: core.summary, handoff_reason: core.handoff_reason, slot_iso: core.slot_iso || null,
      appointment_id: core.appointment_id || null, booking_error: core.booking_error || null, stage_target, opp_status,
      channel: p.channel, ai: core.ai_raw || null },
  },
} }];
"""

LOG_SKIPPED_PARAMS = log_event_params(
    "LCE-03", "'skipped'",
    "{ reason: $json.skip_reason || ($json.claimed === false ? 'duplicate webhook or message burst (already answered)' : 'unknown') }")


def build_reply():
    w = WF("LCE03replyHandlr", "LCE-03 AI Reply Handler",
           "Called by GHL WF03 whenever a lead replies on any channel. Claude decides the next step, code guardrails check it, then the engine replies, books, hands off, nurtures or closes the lead.")
    w.webhook("GHL Inbound Reply", "lce/inbound-reply", P(0, 0))
    gate_block(w, "GHL Inbound Reply", "LCE-03", require_contact=True, require_ai=True)
    w.wait("Debounce Wait", P(5, 0), "={{ Number($('Gate').first().json.settings.reply_debounce_seconds || 20) }}")
    w.ghl("GHL Get Contact", P(6, 0), "GET", "/contacts/{{ " + CTX + ".contact_id }}")
    w.ghl("GHL Find Conversation", P(7, 0), "GET",
          "/conversations/search?locationId={{ " + CTX + ".location_id }}&contactId={{ " + CTX + ".contact_id }}", kind="ver_conv")
    w.code("Pick Conversation", P(8, 0), PICK_CONVERSATION)
    w.switch("Has Conversation?", P(9, 0), "={{ $json.route }}", 2)
    w.ghl("GHL Get Messages", P(10, 0), "GET",
          "/conversations/{{ $json.conversation_id }}/messages?limit=40", kind="ver_conv")
    w.pg("Count AI Replies", P(11, 0), """
SELECT count(*)::int AS n FROM lce.ai_decisions
WHERE location_id = $1 AND contact_id = $2 AND kind = 'reply'
  AND coalesce(reply_text, '') <> '' AND created_at > now() - interval '24 hours'
""", "={{ [ " + CTX + ".location_id, " + CTX + ".contact_id ] }}")
    w.code("Pre-checks", P(12, 0), PRE_CHECKS.replace("$input.first().json;\nconst all", "$('GHL Get Messages').first().json;\nconst all"))
    w.switch("Proceed?", P(13, 0), "={{ $json.route }}", 2)
    w.pg("Claim Message", P(14, 0), CLAIM_SQL,
         "={{ [ " + CTX + ".location_id, $json.latest_message_id, " + CTX + ".contact_id ] }}")
    w.switch("First Time?", P(15, 0), "={{ $json.claimed ? 0 : 1 }}", 2)
    w.pg("Log Skipped", P(15, 2), LOG_EVENT_SQL, LOG_SKIPPED_PARAMS)
    w.switch("Route", P(16, 0), "={{ ({ optout: 0, handoff_direct: 1, ai: 2 })[$('Pre-checks').first().json.next] }}", 3)
    w.code("Opt-out Decision", P(17, -1.6), OPTOUT_DECISION)
    w.code("Direct Handoff Decision", P(17, -0.8), DIRECT_HANDOFF)
    w.switch("Has Calendar?", P(17, 0.6), "={{ " + GATE + ".client.calendar_id ? 0 : 1 }}", 2)
    w.ghl("GHL Free Slots", P(18, 0.3), "GET",
          "/calendars/{{ " + GATE + ".client.calendar_id }}/free-slots?startDate={{ Date.now() + 2 * 3600 * 1000 }}&endDate={{ Date.now() + 7 * 24 * 3600 * 1000 }}&timezone={{ encodeURIComponent(" + GATE + ".client.timezone) }}",
          kind="ver_cal", never_error=True)
    w.code("Build Reply Request", P(19, 0.6),
           REPLY_BUILD.replace("__SYSTEM__", js_str(prompt("reply_system.md"))).replace("__TOOL__", json.dumps(REPLY_TOOL)))
    w.claude("Claude Reply", P(20, 0.6))
    w.code("Guardrails", P(21, 0.6), GUARDRAILS)
    w.switch("Book?", P(22, 0.6), "={{ $json.action === 'book' ? 0 : 1 }}", 2)
    w.ghl("GHL Book Appointment", P(23, 1.4), "POST", "/calendars/events/appointments", kind="ver_cal",
          body="={{ JSON.stringify({ calendarId: " + GATE + ".client.calendar_id, locationId: " + CTX + ".location_id, contactId: " + CTX + ".contact_id, "
               "startTime: $json.slot_iso, endTime: new Date(new Date($json.slot_iso).getTime() + (" + GATE + ".client.appointment_minutes || 60) * 60000).toISOString(), "
               "title: " + GATE + ".client.business_name + ' - ' + ($('Pre-checks').first().json.contact_name || 'Lead') + ' (booked by AI)', appointmentStatus: 'confirmed', toNotify: true }) }}",
          never_error=True, full=True)
    w.code("Booking Result", P(24, 1.4), BOOKING_RESULT)
    w.code("Decision", P(25, 0), DECISION)
    D = "$('Decision').first().json"
    w.switch("Send Reply?", P(26, 0), "={{ " + D + ".reply_text ? 0 : 1 }}", 2)
    w.ghl("GHL Send Message", P(27, -0.8), "POST", "/conversations/messages", kind="ver_conv",
          body="={{ JSON.stringify(" + D + ".send_body) }}")
    w.ghl("GHL Update Contact", P(28, 0), "PUT", "/contacts/{{ " + CTX + ".contact_id }}",
          body="={{ JSON.stringify(" + D + ".contact_update) }}")
    w.switch("Add Tags?", P(29, 0), "={{ " + D + ".tags_add.length ? 0 : 1 }}", 2)
    w.ghl("GHL Add Tags", P(30, -0.8), "POST", "/contacts/{{ " + CTX + ".contact_id }}/tags",
          body="={{ JSON.stringify({ tags: " + D + ".tags_add }) }}")
    w.switch("Remove Tags?", P(31, 0), "={{ " + D + ".tags_remove.length ? 0 : 1 }}", 2)
    w.ghl("GHL Remove Tags", P(32, -0.8), "DELETE", "/contacts/{{ " + CTX + ".contact_id }}/tags",
          body="={{ JSON.stringify({ tags: " + D + ".tags_remove }) }}")
    w.switch("Pipeline Change?", P(33, 0), "={{ (" + D + ".stage_target || " + D + ".opp_status) ? 0 : 1 }}", 2)
    w.ghl("GHL Find Opportunity", P(34, -0.8), "GET",
          "/opportunities/search?location_id={{ " + CTX + ".location_id }}&contact_id={{ " + CTX + ".contact_id }}&pipeline_id={{ " + GATE + ".client.pipeline_id }}&status=open")
    w.code("Plan Opportunity", P(35, -0.8), PLAN_OPPORTUNITY)
    w.switch("Opportunity Action", P(36, -0.8), "={{ $json.route }}", 3)
    w.ghl("GHL Update Opportunity", P(37, -1.6), "PUT", "/opportunities/{{ $json.opportunity_id }}",
          body="={{ JSON.stringify($json.body) }}")
    w.ghl("GHL Create Opportunity", P(37, -0.4), "POST", "/opportunities/", body="={{ JSON.stringify($json.body) }}")
    w.switch("Handoff?", P(38, 0), "={{ " + D + ".action === 'handoff' ? 0 : 1 }}", 2)
    w.ghl("GHL Add Note", P(39, -0.8), "POST", "/contacts/{{ " + CTX + ".contact_id }}/notes",
          body="={{ JSON.stringify({ body: " + D + ".note_body }) }}")
    w.ghl("GHL Create Task", P(40, -0.8), "POST", "/contacts/{{ " + CTX + ".contact_id }}/tasks",
          body="={{ JSON.stringify(" + D + ".task_body) }}")
    w.pg("Log Decision", P(41, 0), LOG_DECISION_SQL, "={{ [ JSON.stringify(" + D + ".log) ] }}")

    w.chain("Allowed?", "Debounce Wait", "GHL Get Contact", "GHL Find Conversation", "Pick Conversation", "Has Conversation?",
            "GHL Get Messages", "Count AI Replies", "Pre-checks", "Proceed?", "Claim Message", "First Time?", "Route")
    w.link("Has Conversation?", "Log Skipped", out=1)
    w.link("Proceed?", "Log Skipped", out=1)
    w.link("First Time?", "Log Skipped", out=1)
    w.link("Route", "Opt-out Decision", out=0)
    w.link("Route", "Direct Handoff Decision", out=1)
    w.link("Route", "Has Calendar?", out=2)
    w.link("Has Calendar?", "GHL Free Slots", out=0)
    w.link("Has Calendar?", "Build Reply Request", out=1)
    w.chain("GHL Free Slots", "Build Reply Request", "Claude Reply", "Guardrails", "Book?")
    w.link("Book?", "GHL Book Appointment", out=0)
    w.link("Book?", "Decision", out=1)
    w.chain("GHL Book Appointment", "Booking Result", "Decision")
    w.link("Opt-out Decision", "Decision")
    w.link("Direct Handoff Decision", "Decision")
    w.link("Decision", "Send Reply?")
    w.link("Send Reply?", "GHL Send Message", out=0)
    w.link("Send Reply?", "GHL Update Contact", out=1)
    w.chain("GHL Send Message", "GHL Update Contact", "Add Tags?")
    w.link("Add Tags?", "GHL Add Tags", out=0)
    w.link("Add Tags?", "Remove Tags?", out=1)
    w.link("GHL Add Tags", "Remove Tags?")
    w.link("Remove Tags?", "GHL Remove Tags", out=0)
    w.link("Remove Tags?", "Pipeline Change?", out=1)
    w.link("GHL Remove Tags", "Pipeline Change?")
    w.link("Pipeline Change?", "GHL Find Opportunity", out=0)
    w.link("Pipeline Change?", "Handoff?", out=1)
    w.chain("GHL Find Opportunity", "Plan Opportunity", "Opportunity Action")
    w.link("Opportunity Action", "GHL Update Opportunity", out=0)
    w.link("Opportunity Action", "GHL Create Opportunity", out=1)
    w.link("Opportunity Action", "Handoff?", out=2)
    w.link("GHL Update Opportunity", "Handoff?")
    w.link("GHL Create Opportunity", "Handoff?")
    w.link("Handoff?", "GHL Add Note", out=0)
    w.link("Handoff?", "Log Decision", out=1)
    w.chain("GHL Add Note", "GHL Create Task", "Log Decision")

    w.sticky(P(0, -1.9), """## LCE-03 AI Reply Handler
Trigger: GHL **WF03 Inbound Reply** webhook -> `/webhook/lce/inbound-reply`.
**Before AI:** debounce wait (a burst of texts gets one answer), skip if DND / opted out / paused / a person already answered, claim the message id (idempotent), STOP keywords handled without AI, max AI replies per 24h.
**AI:** Claude tool call `decide_next_step` with real free calendar slots.
**Guardrails (code):** forced handoff for complaint / emergency / human request, low confidence -> person, only offered slots can be booked, no prices, length limits.""", w=760, h=260)
    w.sticky(P(25, -2.2), """## Apply the decision to GHL
Send reply on the same channel -> update fields -> tags -> forward-only stage move (or mark lost) -> handoff note + task -> log to Postgres.""", w=620, h=150, color=5)
    return w


# =============================================================================
# LCE-04  AI Stalled / Quote Nudge
# =============================================================================
NUDGE_BUILD = AI_HELPERS + r"""
const g = $('Gate').first().json;
const c = g.client;
const contact = $('GHL Get Contact').first().json.contact || {};
const map = c.custom_field_map || {};
const tags = (contact.tags || []).map((t) => String(t).toLowerCase());
let msgs = [];
try {
  const raw = $('GHL Get Messages').first().json;
  msgs = ((raw.messages && raw.messages.messages) || []).map((m, i) => Object.assign({}, m, { _i: i }))
    .filter((m) => typeof m.body === 'string' && m.body.trim() && !/ACTIVITY/.test(String(m.messageType)));
} catch (e) { msgs = []; }
msgs.sort((a, b) => (new Date(a.dateAdded) - new Date(b.dateAdded)) || (b._i - a._i));
const lastInbound = msgs.filter((m) => m.direction === 'inbound').pop();
const opps = ($('GHL Find Opportunity').first().json.opportunities || []).filter((o) => (o.status || 'open') === 'open');
const opp = opps[0] || null;
const stageNames = __STAGE_NAMES__;
const idToKey = Object.fromEntries(Object.entries(c.stage_map || {}).map(([k, v]) => [v, k]));
const stageKey = opp ? idToKey[opp.pipelineStageId] : '';
const days = opp && opp.lastStageChangeAt ? Math.floor((Date.now() - new Date(opp.lastStageChangeAt)) / 86400000) : null;
let skip = '';
if (contact.dnd === true) skip = 'contact is DND';
else if (tags.includes('lce-opted-out') || tags.includes('lce-not-interested')) skip = 'opted out or not interested';
else if (tags.includes('lce-ai-paused') || tags.includes('lce-handoff')) skip = 'a person owns this lead';
else if (!opp) skip = 'no open opportunity';
else if (lastInbound && Date.now() - new Date(lastInbound.dateAdded) < 24 * 3600 * 1000) skip = 'lead replied in the last 24h, conversation is live';
const reasons = {
  quote_followup: 'We sent a written quote and have not heard back.',
  stale_engaged: 'They were chatting with us but went quiet before booking.',
  stale_qualified: 'They look like a good fit but have not booked yet.',
  no_show: 'They missed their appointment and have not rebooked.',
};
const reason = g.input.reason || (stageKey === 'quote_sent' ? 'quote_followup' : 'stale_engaged');
// Follow up on the channel the conversation is already using; fall back to the client's default.
const channelOf = (m) => { const t = String((m && m.messageType) || '').replace(/^TYPE_/, '').toUpperCase();
  return /WHATSAPP/.test(t) ? 'WhatsApp' : /INSTAGRAM|^IG$/.test(t) ? 'IG' : /FACEBOOK|MESSENGER|^FB$/.test(t) ? 'FB'
    : /CHAT/.test(t) ? 'Live_Chat' : /MAIL/.test(t) ? 'Email' : /SMS/.test(t) ? 'SMS' : null; };
const channel = channelOf(lastInbound) || channelOf(msgs[msgs.length - 1]) || c.default_channel || 'SMS';
const profile = [
  'First name: ' + (contact.firstName || 'unknown'),
  'Suburb: ' + [contact.city, contact.postalCode].filter(Boolean).join(' '),
  'Service: ' + cfValue(contact, map, 'lce_service_type'),
  'Original enquiry: ' + cfValue(contact, map, 'lce_enquiry'),
  'Quote value: ' + (cfValue(contact, map, 'lce_quote_value') || (opp && opp.monetaryValue) || 'n/a'),
  'AI summary so far: ' + cfValue(contact, map, 'lce_ai_summary'),
].join('\n');
const SYSTEM = __SYSTEM__;
const system = fill(SYSTEM, {
  agent_name: c.ai_agent_name, business_name: c.business_name, industry: c.industry,
  channel_label: ({ SMS: 'SMS', Email: 'email', Live_Chat: 'website chat', FB: 'Facebook Messenger', IG: 'Instagram DM', WhatsApp: 'WhatsApp' })[channel] || 'SMS',
  reason_text: reasons[reason] || 'The opportunity has not moved for a while.', stage_name: stageNames[stageKey] || 'unknown',
  days_in_stage: days === null ? 'unknown' : days, local_time: localTime(c.timezone), business_context: c.business_context,
  lead_profile: profile,
  transcript: msgs.slice(-12).map((m) => (m.direction === 'inbound' ? 'LEAD: ' : 'US: ') + m.body.replace(/\s+/g, ' ').slice(0, 400)).join('\n') || '(no messages yet)',
});
const request = {
  model: g.ctx.model, max_tokens: 600, system,
  tools: [__TOOL__], tool_choice: { type: 'tool', name: 'write_nudge' },
  messages: [{ role: 'user', content: 'Write the follow-up now.' }],
};
return [{ json: { route: skip ? 1 : 0, skip_reason: skip, request, reason, channel, stage: stageKey } }];
"""

NUDGE_GUARD = AI_HELPERS + r"""
const g = $('Gate').first().json;
const c = g.client;
const b = $('Build Nudge Request').first().json;
const resp = $input.first().json;
const r = toolInput(resp, 'write_nudge');
let msg = String(r.message || '').trim();
let guardrail = null;
let skip = r.skip === true ? (r.skip_reason || 'model chose to skip') : '';
const q = c.qualification_rules || {};
if (!skip && !msg) skip = 'empty message';
if (!skip && !q.allow_price_quotes && /(\$\s?\d)|(\bAUD\b)/i.test(msg)) { skip = 'price in message'; guardrail = 'price_blocked'; }
if (msg.length > 320) { msg = msg.slice(0, 317) + '...'; guardrail = guardrail || 'trimmed'; }
const usage = resp.usage || {};
return [{ json: {
  route: skip ? 1 : 0, skip_reason: skip, message: msg,
  send_body: { type: b.channel, contactId: g.ctx.contact_id, message: msg,
    ...(b.channel === 'Email' ? { subject: 'Following up - ' + c.business_name, html: '<p>' + msg + '</p>' } : {}) },
  log: { location_id: g.ctx.location_id, contact_id: g.ctx.contact_id, kind: 'nudge', inbound_text: b.reason,
    intent: b.reason, confidence: null, action: skip ? 'skip' : 'nudge', reply_text: skip ? null : msg,
    guardrail: guardrail || (skip ? 'skipped: ' + skip : null), model: resp.model || g.ctx.model,
    tokens_in: usage.input_tokens || null, tokens_out: usage.output_tokens || null, raw: r },
} }];
"""


def build_nudge():
    w = WF("LCE04stalledNdge", "LCE-04 AI Stalled & Quote Nudge",
           "Called by GHL WF06 (quote follow-up) and WF07 (stale opportunities). Claude writes one personalised follow-up based on the enquiry and conversation.")
    w.webhook("GHL Stalled Opportunity", "lce/stalled-nudge", P(0, 0))
    gate_block(w, "GHL Stalled Opportunity", "LCE-04", require_contact=True, require_ai=True)
    w.ghl("GHL Get Contact", P(5, 0), "GET", "/contacts/{{ " + CTX + ".contact_id }}")
    w.ghl("GHL Find Opportunity", P(6, 0), "GET",
          "/opportunities/search?location_id={{ " + CTX + ".location_id }}&contact_id={{ " + CTX + ".contact_id }}&pipeline_id={{ " + GATE + ".client.pipeline_id }}&status=open")
    w.ghl("GHL Find Conversation", P(7, 0), "GET",
          "/conversations/search?locationId={{ " + CTX + ".location_id }}&contactId={{ " + CTX + ".contact_id }}", kind="ver_conv")
    w.code("Pick Conversation", P(8, 0), PICK_CONVERSATION)
    w.switch("Has Conversation?", P(9, 0), "={{ $json.route }}", 2)
    w.ghl("GHL Get Messages", P(10, -0.8), "GET", "/conversations/{{ $json.conversation_id }}/messages?limit=30", kind="ver_conv")
    w.code("Build Nudge Request", P(11, 0),
           NUDGE_BUILD.replace("__SYSTEM__", js_str(prompt("nudge_system.md"))).replace("__TOOL__", json.dumps(NUDGE_TOOL))
           .replace("__STAGE_NAMES__", json.dumps(STAGE_NAMES)))
    w.switch("Proceed?", P(12, 0), "={{ $json.route }}", 2)
    w.claude("Claude Nudge", P(13, -0.5))
    w.code("Nudge Guardrails", P(14, -0.5), NUDGE_GUARD)
    w.switch("Send?", P(15, -0.5), "={{ $json.route }}", 2)
    w.ghl("GHL Send Nudge", P(16, -1.2), "POST", "/conversations/messages", kind="ver_conv",
          body="={{ JSON.stringify($('Nudge Guardrails').first().json.send_body) }}")
    w.pg("Log Decision", P(17, -0.5), LOG_DECISION_SQL, "={{ [ JSON.stringify($('Nudge Guardrails').first().json.log) ] }}")
    w.pg("Log Skipped", P(13, 1.5), LOG_EVENT_SQL, log_event_params("LCE-04", "'skipped'", "{ reason: $json.skip_reason }"))
    w.chain("Allowed?", "GHL Get Contact", "GHL Find Opportunity", "GHL Find Conversation", "Pick Conversation", "Has Conversation?")
    w.link("Has Conversation?", "GHL Get Messages", out=0)
    w.link("Has Conversation?", "Build Nudge Request", out=1)
    w.chain("GHL Get Messages", "Build Nudge Request", "Proceed?")
    w.link("Proceed?", "Claude Nudge", out=0)
    w.link("Proceed?", "Log Skipped", out=1)
    w.chain("Claude Nudge", "Nudge Guardrails", "Send?")
    w.link("Send?", "GHL Send Nudge", out=0)
    w.link("Send?", "Log Decision", out=1)
    w.link("GHL Send Nudge", "Log Decision")
    w.sticky(P(0, -1.8), """## LCE-04 AI Stalled & Quote Nudge
Trigger: GHL **WF06 Quote Follow-up** (custom data reason=quote_followup) and **WF07 Stalled Opportunity** (reason=stale_engaged) -> `/webhook/lce/stalled-nudge`.
Skips when: DND / opted out / human owns it / no open opportunity / lead replied in the last 24h.
Claude writes one short, specific message (tool `write_nudge`), code blocks prices and trims length.""", w=760, h=220)
    return w


# =============================================================================
# LCE-05a  DBR Upload   /  LCE-05b  DBR Release
# =============================================================================
DBR_NORMALIZE = r"""
const raw = $input.first().json;
const b = raw.body || {};
const h = raw.headers || {};
return [{ json: {
  client_ref: String(b.location_id || b.client || b.client_slug || ''),
  admin_key: String(h['x-lce-admin-key'] || ''),
  batch_label: String(b.batch_label || ('dbr-' + new Date().toISOString().slice(0, 10))).toLowerCase().replace(/[^a-z0-9-]+/g, '-').slice(0, 40),
  csv: typeof b.csv === 'string' ? b.csv : '',
  rows: Array.isArray(b.rows) ? b.rows : [],
} }];
"""

DBR_PARSE = r"""
const n = $('Normalize').first().json;
const row = $input.first().json;
const client = row.client; const settings = row.settings || {};
const fail = (code, error) => [{ json: { route: 1, status_code: code, response: { ok: false, error } } }];
if (!n.admin_key || n.admin_key !== settings.admin_key) return fail(401, 'invalid x-lce-admin-key');
if (!client) return fail(400, 'unknown client (send location_id or client slug)');

function parseCSV(text) {
  text = text.replace(/^﻿/, '');
  const rows = []; let r = [], f = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; }
      else f += ch;
    } else if (ch === '"') q = true;
    else if (ch === ',') { r.push(f); f = ''; }
    else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; r.push(f); rows.push(r); r = []; f = ''; }
    else f += ch;
  }
  if (f !== '' || r.length) { r.push(f); rows.push(r); }
  return rows.filter((x) => x.some((v) => String(v).trim() !== ''));
}
let records = n.rows;
if (n.csv) {
  const t = parseCSV(n.csv);
  const head = (t.shift() || []).map((x) => x.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_'));
  records = t.map((vals) => Object.fromEntries(head.map((k, i) => [k, (vals[i] || '').trim()])));
}
if (!records.length) return fail(400, 'no rows found (send csv text or rows[])');
if (records.length > 5000) return fail(400, 'max 5000 rows per upload');

const normAU = (p) => {
  if (!p) return '';
  let s = String(p).replace(/[^\d+]/g, '');
  if (s.startsWith('+')) return s;
  if (s.startsWith('0061')) return '+' + s.slice(2);
  if (s.startsWith('61') && s.length === 11) return '+' + s;
  if (s.startsWith('0') && s.length === 10) return '+61' + s.slice(1);
  if (s.startsWith('4') && s.length === 9) return '+61' + s;
  return '';
};
const g = (r, ...keys) => { for (const k of keys) if (r[k]) return String(r[k]).trim(); return ''; };
const seen = new Set();
const out = records.map((r) => {
  const phone = normAU(g(r, 'phone', 'mobile', 'phone_number', 'mobile_number'));
  const email = g(r, 'email', 'email_address').toLowerCase();
  const notes = g(r, 'notes', 'note', 'comments');
  const status = g(r, 'status', 'customer_status').toLowerCase();
  let skip = '';
  if (!phone && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) skip = 'no valid phone or email';
  else if (/(do not contact|dnc|unsubscribed|opted out|deceased)/i.test(notes + ' ' + status)) skip = 'marked do-not-contact';
  const key = phone || email;
  if (!skip && seen.has(key)) skip = 'duplicate in file';
  seen.add(key);
  return {
    location_id: client.location_id, batch_label: n.batch_label,
    first_name: g(r, 'first_name', 'firstname', 'first'), last_name: g(r, 'last_name', 'lastname', 'surname', 'last'),
    phone, email, suburb: g(r, 'suburb', 'city'), postcode: g(r, 'postcode', 'post_code', 'postal_code'),
    last_service: g(r, 'last_service', 'service', 'job_type'), last_job_date: g(r, 'last_job_date', 'last_enquiry_date', 'date'),
    quote_value: g(r, 'quote_value', 'quote', 'value'), notes,
    status: skip ? 'skipped' : 'pending', skip_reason: skip || null,
  };
});
return [{ json: { route: 0, rows: out, client_slug: client.client_slug, batch_label: n.batch_label } }];
"""

DBR_QUEUE_SQL = """
WITH src AS (
  SELECT * FROM jsonb_to_recordset($1::jsonb) AS x(
    location_id text, batch_label text, first_name text, last_name text, phone text, email text, suburb text, postcode text,
    last_service text, last_job_date text, quote_value text, notes text, status text, skip_reason text)
), ins AS (
  INSERT INTO lce.dbr_queue (location_id, batch_label, first_name, last_name, phone, email, suburb, postcode,
                             last_service, last_job_date, quote_value, notes, status, skip_reason)
  SELECT location_id, batch_label, first_name, last_name, nullif(phone, ''), email, suburb, postcode,
         last_service, last_job_date, quote_value, notes, status, skip_reason FROM src
  ON CONFLICT DO NOTHING
  RETURNING status
)
SELECT (SELECT count(*) FROM src)::int AS received,
       (SELECT count(*) FROM ins WHERE status = 'pending')::int AS queued,
       (SELECT count(*) FROM ins WHERE status = 'skipped')::int AS skipped,
       ((SELECT count(*) FROM src) - (SELECT count(*) FROM ins))::int AS already_in_queue
"""


def build_dbr_upload():
    w = WF("LCE05aDbrUpload0", "LCE-05a DBR Upload",
           "Admin endpoint: loads an old-customer / old-lead list into the reactivation queue after cleaning and do-not-contact checks.")
    w.webhook("DBR Upload Webhook", "lce/admin/dbr-upload", P(0, 0), response="responseNode")
    w.code("Normalize", P(1, 0), DBR_NORMALIZE)
    w.pg("Load Client", P(2, 0), LOAD_CLIENT_SQL, "={{ [ $json.client_ref ] }}")
    w.code("Validate & Parse CSV", P(3, 0), DBR_PARSE)
    w.switch("Valid?", P(4, 0), "={{ $json.route }}", 2)
    w.pg("Queue Rows", P(5, 0), DBR_QUEUE_SQL, "={{ [ JSON.stringify($json.rows) ] }}")
    w.code("Result", P(6, 0), r"""
const v = $('Validate & Parse CSV').first().json;
return [{ json: { status_code: 200, response: { ok: true, client: v.client_slug, batch_label: v.batch_label, ...$input.first().json,
  next: 'Rows are released to GHL in small batches by LCE-05b during business hours (tag lce-dbr starts GHL WF08).' } } }];
""")
    w.respond("Respond OK", P(7, 0), "={{ JSON.stringify($json.response) }}")
    w.respond("Respond Error", P(5, 1.5), "={{ JSON.stringify($json.response) }}")
    w.chain("DBR Upload Webhook", "Normalize", "Load Client", "Validate & Parse CSV", "Valid?", "Queue Rows", "Result", "Respond OK")
    w.link("Valid?", "Respond Error", out=1)
    w.sticky(P(0, -1.6), """## LCE-05a DBR Upload
POST `/webhook/lce/admin/dbr-upload`, header `x-lce-admin-key`, body `{ "client": "sunpeak-solar", "batch_label": "winter-2026", "csv": "<csv text>" }`.
Cleans phones to +61, drops rows without phone/email, rows marked DNC / unsubscribed, and duplicates. Nothing is sent from here.""", w=720, h=190)
    return w


DBR_CLAIM_SQL = """
WITH params AS (
  SELECT $1::boolean AS force, nullif($2::text, '') AS only_loc, $3::text AS key, $4::text AS source
), auth AS (
  SELECT (p.source = 'schedule' OR p.key = (SELECT value FROM lce.settings WHERE key = 'admin_key')) AS ok FROM params p
), eligible AS (
  SELECT c.location_id, c.dbr_batch_size, c.dbr_daily_cap,
         (SELECT count(*) FROM lce.dbr_queue q
           WHERE q.location_id = c.location_id AND q.status = 'released'
             AND q.released_at >= (date_trunc('day', now() AT TIME ZONE c.timezone) AT TIME ZONE c.timezone)) AS released_today
  FROM lce.clients c CROSS JOIN params p CROSS JOIN auth a
  WHERE a.ok AND c.status = 'active'
    AND (p.only_loc IS NULL OR c.location_id = p.only_loc OR c.client_slug = p.only_loc)
    AND (
      p.force
      OR (extract(isodow FROM now() AT TIME ZONE c.timezone) BETWEEN 1 AND 5
          AND (now() AT TIME ZONE c.timezone)::time BETWEEN time '09:30' AND time '17:00')
      OR (extract(isodow FROM now() AT TIME ZONE c.timezone) = 6
          AND (now() AT TIME ZONE c.timezone)::time BETWEEN time '10:00' AND time '13:00')
    )
), picked AS (
  SELECT q.id
  FROM eligible e
  CROSS JOIN LATERAL (
    SELECT id FROM lce.dbr_queue q
    WHERE q.location_id = e.location_id AND q.status = 'pending'
    ORDER BY id
    LIMIT greatest(0, least(e.dbr_batch_size, e.dbr_daily_cap - e.released_today))
    FOR UPDATE SKIP LOCKED
  ) q
), upd AS (
  UPDATE lce.dbr_queue q SET status = 'released', released_at = now()
  FROM picked WHERE q.id = picked.id
  RETURNING q.*
)
SELECT upd.id AS queue_id, upd.location_id, upd.batch_label, upd.first_name, upd.last_name, upd.phone, upd.email,
       upd.suburb, upd.postcode, upd.last_service, upd.last_job_date, upd.quote_value,
       c.ghl_token, c.custom_field_map, s.ghl_api_base, s.ghl_version, s.ghl_cf_value_key
FROM upd
JOIN lce.clients c USING (location_id)
CROSS JOIN (SELECT max(value) FILTER (WHERE key = 'ghl_api_base') AS ghl_api_base,
                   max(value) FILTER (WHERE key = 'ghl_version') AS ghl_version,
                   max(value) FILTER (WHERE key = 'ghl_cf_value_key') AS ghl_cf_value_key FROM lce.settings) s
"""

DBR_TRIGGER_INFO = r"""
const j = $input.first().json;
if (j.body !== undefined || j.headers !== undefined) {
  const b = j.body || {};
  return [{ json: { source: 'webhook', force: b.force === true || b.force === 'true', only_loc: String(b.client || b.location_id || ''),
    key: String((j.headers || {})['x-lce-admin-key'] || '') } }];
}
return [{ json: { source: 'schedule', force: false, only_loc: '', key: '' } }];
"""

DBR_BUILD_UPSERT = r"""
return $input.all().map((it) => {
  const r = it.json;
  const map = r.custom_field_map || {};
  const cf = [];
  const VK = r.ghl_cf_value_key || 'field_value';
  const add = (k, v) => { if (map[k] && v) cf.push({ id: map[k], [VK]: String(v) }); };
  add('lce_last_service', r.last_service); add('lce_last_job_date', r.last_job_date);
  add('lce_quote_value', r.quote_value); add('lce_campaign', 'dbr');
  const body = { locationId: r.location_id, country: 'AU', source: 'LCE Reactivation ' + r.batch_label, customFields: cf };
  if (r.first_name) body.firstName = r.first_name;
  if (r.last_name) body.lastName = r.last_name;
  if (r.phone) body.phone = r.phone;
  if (r.email) body.email = r.email;
  if (r.suburb) body.city = r.suburb;
  if (r.postcode) body.postalCode = r.postcode;
  return { json: { queue_id: r.queue_id, base: r.ghl_api_base, ver: r.ghl_version, token: r.ghl_token,
    tags: ['lce-dbr', ('lce-dbr-' + r.batch_label).slice(0, 40)], body } };
});
"""

DBR_CHECK = r"""
const built = $('Build Upsert').all();
return $input.all().map((it, i) => {
  const res = it.json; const b = built[i].json;
  const ok = res.statusCode >= 200 && res.statusCode < 300 && res.body && res.body.contact && res.body.contact.id;
  return { json: { route: ok ? 0 : 1, queue_id: b.queue_id, base: b.base, ver: b.ver, token: b.token, tags: b.tags,
    contact_id: ok ? res.body.contact.id : null, error: ok ? null : ('HTTP ' + res.statusCode + ' ' + JSON.stringify(res.body || {}).slice(0, 200)) },
    pairedItem: { item: i } };
});
"""


def build_dbr_release():
    w = WF("LCE05bDbrRelease", "LCE-05b DBR Release",
           "Every 30 minutes in business hours (client time zone) releases the next small batch of the reactivation queue to GHL, respecting each client's daily cap.")
    w.schedule("Every 30 Minutes", P(0, 0), 30)
    w.webhook("Release Now Webhook", "lce/admin/dbr-release-now", P(0, 1))
    w.code("Trigger Info", P(1, 0.5), DBR_TRIGGER_INFO)
    w.pg("Claim Batch", P(2, 0.5), DBR_CLAIM_SQL, "={{ [ $json.force, $json.only_loc, $json.key, $json.source ] }}")
    w.code("Build Upsert", P(3, 0.5), DBR_BUILD_UPSERT)
    w.http("GHL Upsert Contact", P(4, 0.5), "POST", "={{ $json.base }}/contacts/upsert",
           headers=[("Authorization", "=Bearer {{ $json.token }}"), ("Version", "={{ $json.ver }}"), ("Accept", "application/json")],
           body="={{ JSON.stringify($json.body) }}", never_error=True, full=True)
    w.nodes[-1]["parameters"]["options"]["batching"] = {"batch": {"batchSize": 5, "batchInterval": 1000}}
    w.code("Check Upsert", P(5, 0.5), DBR_CHECK)
    w.switch("Upsert OK?", P(6, 0.5), "={{ $json.route }}", 2)
    w.http("GHL Add DBR Tags", P(7, 0), "POST", "={{ $json.base }}/contacts/{{ $json.contact_id }}/tags",
           headers=[("Authorization", "=Bearer {{ $json.token }}"), ("Version", "={{ $json.ver }}"), ("Accept", "application/json")],
           body="={{ JSON.stringify({ tags: $json.tags }) }}")
    w.nodes[-1]["parameters"]["options"]["batching"] = {"batch": {"batchSize": 5, "batchInterval": 1000}}
    w.pg("Mark Released", P(8, 0), "UPDATE lce.dbr_queue SET ghl_contact_id = $1 WHERE id = $2 RETURNING id",
         "={{ [ $('Check Upsert').item.json.contact_id, $('Check Upsert').item.json.queue_id ] }}")
    w.pg("Mark Error", P(7, 1.2), "UPDATE lce.dbr_queue SET status = 'error', skip_reason = $1 WHERE id = $2 RETURNING id",
         "={{ [ $json.error, $json.queue_id ] }}")
    w.link("Every 30 Minutes", "Trigger Info")
    w.link("Release Now Webhook", "Trigger Info")
    w.chain("Trigger Info", "Claim Batch", "Build Upsert", "GHL Upsert Contact", "Check Upsert", "Upsert OK?")
    w.link("Upsert OK?", "GHL Add DBR Tags", out=0)
    w.link("Upsert OK?", "Mark Error", out=1)
    w.link("GHL Add DBR Tags", "Mark Released")
    w.sticky(P(0, -1.6), """## LCE-05b DBR Release
Schedule: every 30 min. Releases only Mon-Fri 9:30-17:00 and Sat 10:00-13:00 in each client's own time zone, max `dbr_batch_size` per run and `dbr_daily_cap` per day.
Manual: POST `/webhook/lce/admin/dbr-release-now` with `x-lce-admin-key` and `{ "client": "sunpeak-solar", "force": true }` (force ignores the time window, not the daily cap).
Each contact is upserted and tagged **lce-dbr**, which starts GHL **WF08 Database Reactivation**.""", w=760, h=230)
    return w


# =============================================================================
# LCE-06  Client Onboarding
# =============================================================================
ONBOARD_NORMALIZE = r"""
const raw = $input.first().json;
return [{ json: { location_id: String((raw.body || {}).location_id || ''), profile: raw.body || {}, admin_key: String((raw.headers || {})['x-lce-admin-key'] || '') } }];
"""

ONBOARD_GATE = r"""
const n = $('Normalize').first().json;
const row = $input.first().json;
const settings = row.settings || {};
const p = n.profile;
const fail = (code, error) => [{ json: { route: 1, status_code: code, response: { ok: false, error } } }];
if (!n.admin_key || n.admin_key !== settings.admin_key) return fail(401, 'invalid x-lce-admin-key');
const required = ['location_id', 'ghl_token', 'client_slug', 'business_name', 'industry', 'timezone', 'business_context'];
const missing = required.filter((k) => !p[k] || String(p[k]).startsWith('PASTE_') || String(p[k]).startsWith('pit-PASTE'));
if (missing.length) return fail(400, 'missing or placeholder fields: ' + missing.join(', '));
if (!/^[a-z0-9-]{3,40}$/.test(p.client_slug)) return fail(400, 'client_slug must be lowercase letters, numbers and dashes');
try { new Date().toLocaleString('en-AU', { timeZone: p.timezone }); } catch (e) { return fail(400, 'invalid timezone ' + p.timezone); }
const ctx = { location_id: p.location_id, token: p.ghl_token, base: settings.ghl_api_base, ver: settings.ghl_version,
  ver_conv: settings.ghl_version_conversations, ver_cal: settings.ghl_version_calendars };
return [{ json: { route: 0, ctx, profile: p, existing: !!row.client } }];
"""

ONBOARD_BUILD = r"""
const g = $('Gate').first().json;
const p = g.profile;
const res = (name) => { try { return $(name).first().json; } catch (e) { return { statusCode: 0, body: {} }; } };
const ok = (r) => r.statusCode >= 200 && r.statusCode < 300;
const norm = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
const checks = [];
const add = (item, pass, detail, critical = true) => checks.push({ item, pass: !!pass, critical, detail });

const loc = res('GHL Get Location');
add('Private Integration token works for this sub-account', ok(loc),
  ok(loc) ? 'Connected to "' + ((loc.body.location || {}).name || '') + '"' : 'HTTP ' + loc.statusCode + ' ' + JSON.stringify(loc.body || {}).slice(0, 160));

const PIPELINE = p.pipeline_name || 'LCE Lead Conversion';
const STAGES = __STAGES__;
const pipes = (res('GHL Get Pipelines').body || {}).pipelines || [];
const pipe = pipes.find((x) => norm(x.name) === norm(PIPELINE));
add('Pipeline "' + PIPELINE + '" exists', pipe, pipe ? pipe.id : 'Not found. Pipelines seen: ' + pipes.map((x) => x.name).join(', '));
const stage_map = {};
for (const [k, name] of Object.entries(STAGES)) {
  const s = ((pipe && pipe.stages) || []).find((x) => norm(x.name) === norm(name));
  if (s) stage_map[k] = s.id;
}
const missingStages = Object.entries(STAGES).filter(([k]) => !stage_map[k]).map(([, v]) => v);
add('All 9 pipeline stages found', pipe && !missingStages.length, missingStages.length ? 'Missing: ' + missingStages.join(', ') : 'ok');

const KEYS = __KEYS__;
const cfs = (res('GHL Get Custom Fields').body || {}).customFields || [];
const custom_field_map = {};
for (const key of KEYS) {
  const f = cfs.find((x) => String(x.fieldKey || '').replace(/^contact\./, '') === key);
  if (f) custom_field_map[key] = f.id;
}
const missingFields = KEYS.filter((k) => !custom_field_map[k]);
add('All 16 LCE custom fields found', !missingFields.length, missingFields.length ? 'Missing keys: ' + missingFields.join(', ') : 'ok');

const cvs = (res('GHL Get Custom Values').body || {}).customValues || [];
const secretCv = cvs.find((x) => norm(x.name) === norm('LCE Webhook Secret') || /lce_webhook_secret/.test(String(x.fieldKey || '')));
add('Custom value "LCE Webhook Secret" exists', secretCv, secretCv ? secretCv.id : 'Create it in Settings > Custom Values');

const cals = (res('GHL Get Calendars').body || {}).calendars || [];
const CAL = p.calendar_name || 'LCE Site Assessment';
const cal = cals.find((x) => norm(x.name) === norm(CAL));
add('Calendar "' + CAL + '" exists (AI books into it)', cal, cal ? cal.id : 'Not found. The AI will send the booking link instead.', false);

const users = (res('GHL Get Users').body || {}).users || [];
const hu = p.handoff_user_email ? users.find((u) => String(u.email || '').toLowerCase() === String(p.handoff_user_email).toLowerCase()) : null;
if (p.handoff_user_email) add('Handoff user ' + p.handoff_user_email + ' found', hu, hu ? hu.id : 'Not found, tasks will be unassigned', false);

const ready = checks.every((c) => c.pass || !c.critical);
const record = {
  location_id: p.location_id, client_slug: p.client_slug, status: ready ? 'active' : 'paused',
  business_name: p.business_name, industry: p.industry, timezone: p.timezone, ghl_token: p.ghl_token,
  ai_enabled: p.ai_enabled !== false, ai_model: p.ai_model || null, ai_agent_name: p.ai_agent_name || 'Sam',
  owner_name: p.owner_name || null, business_phone: p.business_phone || null, booking_link: p.booking_link || null,
  service_area: p.service_area || null, business_hours: p.business_hours || 'Mon-Fri 8am-5pm',
  business_context: p.business_context, qualification_rules: p.qualification_rules || {}, handoff_rules: p.handoff_rules || null,
  pipeline_id: pipe ? pipe.id : null, stage_map, custom_field_map, calendar_id: cal ? cal.id : null,
  appointment_minutes: Number(p.appointment_minutes || 60), handoff_user_id: hu ? hu.id : null,
  default_channel: p.default_channel || 'SMS', dbr_daily_cap: Number(p.dbr_daily_cap || 100), dbr_batch_size: Number(p.dbr_batch_size || 20),
  outbound_webhook_url: p.outbound_webhook_url || null, rotate_secret: p.rotate_secret === true,
  onboarding_report: { checks, at: new Date().toISOString() },
};
// Custom values the SMS/email templates use. Onboarding fills them from the profile.
const CV = { 'LCE Business Name': p.business_name, 'LCE Agent Name': p.ai_agent_name, 'LCE Owner Name': p.owner_name,
  'LCE Business Phone': p.business_phone, 'LCE Booking Link': p.booking_link, 'LCE Review Link': p.review_link,
  'LCE Service Area': p.service_area, 'LCE DBR Topic': p.dbr_topic };
const cv_updates = [];
const cvMissing = [];
for (const [name, value] of Object.entries(CV)) {
  const found = cvs.find((x) => norm(x.name) === norm(name));
  if (!found) { cvMissing.push(name); continue; }
  if (value) cv_updates.push({ cv_id: found.id, name, value: String(value) });
}
add('Template custom values exist (LCE Business Name, Agent Name, ...)', !cvMissing.length, cvMissing.length ? 'Missing: ' + cvMissing.join(', ') : 'ok', false);
return [{ json: { record, checks, ready: checks.every((c) => c.pass || !c.critical), secret_cv_id: secretCv ? secretCv.id : null, cv_updates } }];
"""

ONBOARD_SAVE_SQL = """
INSERT INTO lce.clients AS c (location_id, client_slug, status, business_name, industry, timezone, ghl_token, webhook_secret,
  ai_enabled, ai_model, ai_agent_name, owner_name, business_phone, booking_link, service_area, business_hours, business_context,
  qualification_rules, handoff_rules, pipeline_id, stage_map, custom_field_map, calendar_id, appointment_minutes, handoff_user_id,
  default_channel, dbr_daily_cap, dbr_batch_size, outbound_webhook_url, onboarding_report)
SELECT x.location_id, x.client_slug, x.status, x.business_name, x.industry, x.timezone, x.ghl_token,
  md5(random()::text || clock_timestamp()::text || x.location_id),
  x.ai_enabled, x.ai_model, x.ai_agent_name, x.owner_name, x.business_phone, x.booking_link, x.service_area, x.business_hours,
  x.business_context, x.qualification_rules, x.handoff_rules, x.pipeline_id, x.stage_map, x.custom_field_map, x.calendar_id,
  x.appointment_minutes, x.handoff_user_id, x.default_channel, x.dbr_daily_cap, x.dbr_batch_size, x.outbound_webhook_url, x.onboarding_report
FROM jsonb_to_record($1::jsonb) AS x(location_id text, client_slug text, status text, business_name text, industry text, timezone text,
  ghl_token text, ai_enabled boolean, ai_model text, ai_agent_name text, owner_name text, business_phone text, booking_link text,
  service_area text, business_hours text, business_context text, qualification_rules jsonb, handoff_rules text, pipeline_id text,
  stage_map jsonb, custom_field_map jsonb, calendar_id text, appointment_minutes int, handoff_user_id text, default_channel text,
  dbr_daily_cap int, dbr_batch_size int, outbound_webhook_url text, onboarding_report jsonb, rotate_secret boolean)
ON CONFLICT (location_id) DO UPDATE SET
  client_slug = EXCLUDED.client_slug, status = EXCLUDED.status, business_name = EXCLUDED.business_name, industry = EXCLUDED.industry,
  timezone = EXCLUDED.timezone, ghl_token = EXCLUDED.ghl_token,
  webhook_secret = CASE WHEN ($1::jsonb ->> 'rotate_secret')::boolean IS TRUE THEN EXCLUDED.webhook_secret ELSE c.webhook_secret END,
  ai_enabled = EXCLUDED.ai_enabled, ai_model = EXCLUDED.ai_model, ai_agent_name = EXCLUDED.ai_agent_name, owner_name = EXCLUDED.owner_name,
  business_phone = EXCLUDED.business_phone, booking_link = EXCLUDED.booking_link, service_area = EXCLUDED.service_area,
  business_hours = EXCLUDED.business_hours, business_context = EXCLUDED.business_context, qualification_rules = EXCLUDED.qualification_rules,
  handoff_rules = EXCLUDED.handoff_rules, pipeline_id = EXCLUDED.pipeline_id, stage_map = EXCLUDED.stage_map,
  custom_field_map = EXCLUDED.custom_field_map, calendar_id = EXCLUDED.calendar_id, appointment_minutes = EXCLUDED.appointment_minutes,
  handoff_user_id = EXCLUDED.handoff_user_id, default_channel = EXCLUDED.default_channel, dbr_daily_cap = EXCLUDED.dbr_daily_cap,
  dbr_batch_size = EXCLUDED.dbr_batch_size, outbound_webhook_url = EXCLUDED.outbound_webhook_url,
  onboarding_report = EXCLUDED.onboarding_report, updated_at = now()
RETURNING location_id, client_slug, status, webhook_secret
"""

ONBOARD_REPORT = r"""
const b = $('Build Client Config').first().json;
const saved = $('Save Client').first().json;
let results = [];
try { results = $('GHL Set Custom Values').all().map((it, i) => ({ name: $('Custom Value Updates').all()[i].json.name, ok: it.json.statusCode >= 200 && it.json.statusCode < 300 })); } catch (e) { results = []; }
const secretWritten = results.some((r) => r.name === 'LCE Webhook Secret' && r.ok);
const others = results.filter((r) => r.name !== 'LCE Webhook Secret');
const checks = b.checks.concat([
  { item: 'Webhook secret written to GHL custom value', pass: secretWritten, critical: true,
    detail: secretWritten ? 'ok' : 'Could not write it. Paste this into Settings > Custom Values > LCE Webhook Secret: ' + saved.webhook_secret },
  { item: 'Template custom values filled from the profile', pass: others.every((r) => r.ok), critical: false,
    detail: others.length ? others.map((r) => r.name + (r.ok ? ' ok' : ' FAILED')).join(', ') : 'nothing to fill' },
]);
const ready = checks.every((c) => c.pass || !c.critical);
const next = ready
  ? ['Client is ACTIVE.', 'Send a test lead: scripts\\send-test-lead.ps1 -Client ' + saved.client_slug + ' -Phone <your mobile> -Email <your email>',
     'Reply to the message and watch the LCE-03 execution in n8n.']
  : ['Client saved as PAUSED. Fix the failed checks in GHL and run onboarding again (it is safe to re-run).'];
return [{ json: { status_code: 200, response: { ok: ready, client: saved.client_slug, location_id: saved.location_id,
  status: ready ? saved.status : 'paused', checks, next_steps: next } } }];
"""


def build_onboarding():
    w = WF("LCE06onboarding0", "LCE-06 Client Onboarding",
           "Admin endpoint: takes a client profile + Private Integration token, discovers pipeline/stage/field/calendar IDs in the sub-account, saves the client config, writes the webhook secret into GHL and returns a checklist.")
    w.webhook("Onboard Webhook", "lce/admin/onboard", P(0, 0), response="responseNode")
    w.code("Normalize", P(1, 0), ONBOARD_NORMALIZE)
    w.pg("Load Settings", P(2, 0), LOAD_CLIENT_SQL, "={{ [ $json.location_id ] }}")
    w.code("Gate", P(3, 0), ONBOARD_GATE)
    w.switch("Valid?", P(4, 0), "={{ $json.route }}", 2)
    w.ghl("GHL Get Location", P(5, 0), "GET", "/locations/{{ " + CTX + ".location_id }}", never_error=True, full=True)
    w.ghl("GHL Get Pipelines", P(6, 0), "GET", "/opportunities/pipelines?locationId={{ " + CTX + ".location_id }}", never_error=True, full=True)
    w.ghl("GHL Get Custom Fields", P(7, 0), "GET", "/locations/{{ " + CTX + ".location_id }}/customFields", never_error=True, full=True)
    w.ghl("GHL Get Custom Values", P(8, 0), "GET", "/locations/{{ " + CTX + ".location_id }}/customValues", never_error=True, full=True)
    w.ghl("GHL Get Calendars", P(9, 0), "GET", "/calendars/?locationId={{ " + CTX + ".location_id }}", kind="ver_cal", never_error=True, full=True)
    w.ghl("GHL Get Users", P(10, 0), "GET", "/users/?locationId={{ " + CTX + ".location_id }}", never_error=True, full=True)
    w.code("Build Client Config", P(11, 0), ONBOARD_BUILD.replace("__STAGES__", json.dumps(STAGE_NAMES)).replace("__KEYS__", json.dumps(CUSTOM_FIELD_KEYS)))
    w.pg("Save Client", P(12, 0), ONBOARD_SAVE_SQL, "={{ [ JSON.stringify($json.record) ] }}")
    w.code("Custom Value Updates", P(13, 0), r"""
const b = $('Build Client Config').first().json;
const saved = $('Save Client').first().json;
const items = (b.cv_updates || []).slice();
if (b.secret_cv_id) items.unshift({ cv_id: b.secret_cv_id, name: 'LCE Webhook Secret', value: saved.webhook_secret });
if (!items.length) return [{ json: { skip: true } }];
return items.map((x) => ({ json: x }));
""")
    w.switch("Anything To Write?", P(14, 0), "={{ $json.skip ? 1 : 0 }}", 2)
    w.ghl("GHL Set Custom Values", P(15, -0.8), "PUT",
          "/locations/{{ " + CTX + ".location_id }}/customValues/{{ $json.cv_id }}",
          body="={{ JSON.stringify({ name: $json.name, value: $json.value }) }}", never_error=True, full=True)
    w.code("Report", P(16, 0), ONBOARD_REPORT)
    w.respond("Respond Report", P(17, 0), "={{ JSON.stringify($json.response) }}")
    w.respond("Respond Error", P(5, 1.5), "={{ JSON.stringify($json.response) }}")
    w.chain("Onboard Webhook", "Normalize", "Load Settings", "Gate", "Valid?", "GHL Get Location", "GHL Get Pipelines",
            "GHL Get Custom Fields", "GHL Get Custom Values", "GHL Get Calendars", "GHL Get Users", "Build Client Config",
            "Save Client", "Custom Value Updates", "Anything To Write?")
    w.link("Valid?", "Respond Error", out=1)
    w.link("Anything To Write?", "GHL Set Custom Values", out=0)
    w.link("Anything To Write?", "Report", out=1)
    w.chain("GHL Set Custom Values", "Report", "Respond Report")
    w.sticky(P(0, -1.8), """## LCE-06 Client Onboarding (the 10-minute onboarding)
POST `/webhook/lce/admin/onboard` with header `x-lce-admin-key` and the client profile JSON (see `config/clients/*.json`).
Finds the LCE pipeline + 9 stages, 16 custom fields, the calendar and the handoff user by name, saves everything to `lce.clients`, generates the client's webhook secret and writes it plus the template custom values (business name, agent name, booking link...) into GHL.
Safe to re-run. Returns a pass/fail checklist.""", w=760, h=220)
    return w


# =============================================================================
# LCE-07  Won Job Sync
# =============================================================================
WON_PAYLOAD = AI_HELPERS + r"""
const g = $('Gate').first().json;
const c = g.client;
const contact = $('GHL Get Contact').first().json.contact || {};
const map = c.custom_field_map || {};
const opps = ($input.first().json.opportunities || []).filter((o) => o.status === 'won')
  .sort((a, b) => new Date(b.lastStatusChangeAt || b.updatedAt || 0) - new Date(a.lastStatusChangeAt || a.updatedAt || 0));
const opp = opps[0] || {};
const payload = {
  event: 'job_won', source: 'lead-conversion-engine', client: c.client_slug, business_name: c.business_name,
  customer: { first_name: contact.firstName || '', last_name: contact.lastName || '', phone: contact.phone || '', email: contact.email || '',
    address: { line1: contact.address1 || '', suburb: contact.city || '', state: contact.state || '', postcode: contact.postalCode || '', country: 'AU' } },
  job: { title: opp.name || cfValue(contact, map, 'lce_service_type') || 'New job', service_type: cfValue(contact, map, 'lce_service_type'),
    description: cfValue(contact, map, 'lce_enquiry'), value: opp.monetaryValue || cfValue(contact, map, 'lce_quote_value') || null,
    ghl_opportunity_id: opp.id || null, ghl_contact_id: contact.id, won_at: new Date().toISOString() },
  notes: cfValue(contact, map, 'lce_ai_summary'),
};
return [{ json: { payload } }];
"""


def build_won_sync():
    w = WF("LCE07wonJobSync0", "LCE-07 Won Job Sync",
           "Called by GHL WF11 when an opportunity is marked Won. Pushes a clean job payload to the client's job-management tool (ServiceM8, Tradify, simPRO, Zapier, Make...) if they have one.")
    w.webhook("GHL Opportunity Won", "lce/opportunity-won", P(0, 0))
    gate_block(w, "GHL Opportunity Won", "LCE-07", require_contact=True, require_ai=False)
    w.switch("Has Outbound URL?", P(5, 0), "={{ " + GATE + ".client.outbound_webhook_url ? 0 : 1 }}", 2)
    w.ghl("GHL Get Contact", P(6, -0.5), "GET", "/contacts/{{ " + CTX + ".contact_id }}")
    w.ghl("GHL Find Won Opportunity", P(7, -0.5), "GET",
          "/opportunities/search?location_id={{ " + CTX + ".location_id }}&contact_id={{ " + CTX + ".contact_id }}&status=won")
    w.code("Build Job Payload", P(8, -0.5), WON_PAYLOAD)
    w.http("Push To Job System", P(9, -0.5), "POST", "={{ " + GATE + ".client.outbound_webhook_url }}",
           body="={{ JSON.stringify($json.payload) }}", never_error=True, full=True)
    w.pg("Log Sync", P(10, -0.5), LOG_EVENT_SQL,
         log_event_params("LCE-07", "($json.statusCode >= 200 && $json.statusCode < 300 ? 'ok' : 'failed')",
                          "{ http_status: $json.statusCode, response: JSON.stringify($json.body || '').slice(0, 300) }"))
    w.pg("Log No URL", P(6, 1), LOG_EVENT_SQL, log_event_params("LCE-07", "'skipped'", "{ reason: 'no outbound_webhook_url set' }"))
    w.chain("Allowed?", "Has Outbound URL?")
    w.link("Has Outbound URL?", "GHL Get Contact", out=0)
    w.link("Has Outbound URL?", "Log No URL", out=1)
    w.chain("GHL Get Contact", "GHL Find Won Opportunity", "Build Job Payload", "Push To Job System", "Log Sync")
    w.sticky(P(0, -1.8), """## LCE-07 Won Job Sync
Trigger: GHL **WF11 Won / Lost** webhook -> `/webhook/lce/opportunity-won`.
If the client has `outbound_webhook_url` set, pushes customer + job details to their job-management system. Otherwise logs and stops.""", w=640, h=170)
    return w


# =============================================================================
# LCE-99  Error Handler
# =============================================================================
ERROR_FORMAT = r"""
const e = $input.first().json;
const ex = e.execution || {};
const wf = e.workflow || {};
const err = ex.error || {};
return [{ json: { row: {
  workflow_name: wf.name || 'unknown', node_name: ex.lastNodeExecuted || (err.node && err.node.name) || '',
  message: String(err.message || err.description || 'unknown error').slice(0, 1000),
  execution_id: String(ex.id || ''), execution_url: ex.url || '' } } }];
"""

ERROR_SAVE_SQL = """
WITH ins AS (
  INSERT INTO lce.errors (workflow_name, node_name, message, execution_id, execution_url)
  SELECT x.workflow_name, x.node_name, x.message, x.execution_id, x.execution_url
  FROM jsonb_to_record($1::jsonb) AS x(workflow_name text, node_name text, message text, execution_id text, execution_url text)
  RETURNING id
)
SELECT (SELECT id FROM ins) AS id, coalesce((SELECT value FROM lce.settings WHERE key = 'alert_webhook_url'), '') AS alert_url
"""


def build_error():
    w = WF("LCE99errorHandlr", "LCE-99 Error Handler",
           "Error workflow for every LCE workflow: saves the error to Postgres and posts an alert to Slack/Discord/Teams if alert_webhook_url is set.")
    w.add("Error Trigger", "n8n-nodes-base.errorTrigger", 1, P(0, 0), {})
    w.code("Format Error", P(1, 0), ERROR_FORMAT)
    w.pg("Save Error", P(2, 0), ERROR_SAVE_SQL, "={{ [ JSON.stringify($json.row) ] }}")
    w.switch("Alert URL Set?", P(3, 0), "={{ $json.alert_url ? 0 : 1 }}", 2)
    w.http("Send Alert", P(4, -0.5), "POST", "={{ $json.alert_url }}",
           body="={{ JSON.stringify({ text: ':rotating_light: LCE error in ' + $('Format Error').first().json.row.workflow_name + ' / ' + $('Format Error').first().json.row.node_name + ': ' + $('Format Error').first().json.row.message + ' ' + $('Format Error').first().json.row.execution_url, content: 'LCE error in ' + $('Format Error').first().json.row.workflow_name + ': ' + $('Format Error').first().json.row.message }) }}",
           never_error=True)
    w.chain("Error Trigger", "Format Error", "Save Error", "Alert URL Set?")
    w.link("Alert URL Set?", "Send Alert", out=0)
    return w


BUILDERS = [build_intake, build_qualify, build_reply, build_nudge, build_dbr_upload, build_dbr_release,
            build_onboarding, build_won_sync, build_error]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for b in BUILDERS:
        w = b()
        fname = w.name.split(" ")[0] + ".json"
        (OUT / fname).write_text(json.dumps(w.to_json(), indent=2))
        print(f"{fname:14s} {len(w.nodes):3d} nodes  {w.name}")


if __name__ == "__main__":
    main()
