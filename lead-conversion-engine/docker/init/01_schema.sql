-- Lead Conversion Engine (LCE) - application schema
-- Runs automatically the first time the Postgres container starts.
-- n8n keeps its own data in the "n8n" database. LCE data lives in the "lce" database.

CREATE DATABASE lce;
\connect lce

CREATE SCHEMA IF NOT EXISTS lce;

-- Global settings (one row per key). Same n8n instance serves every client.
CREATE TABLE lce.settings (
  key         text PRIMARY KEY,
  value       text NOT NULL,
  description text
);

INSERT INTO lce.settings (key, value, description) VALUES
  ('ghl_api_base',              'https://services.leadconnectorhq.com', 'GoHighLevel API v2 base URL'),
  ('ghl_version',               '2021-07-28', 'Version header for contacts, opportunities, calendars, locations'),
  ('ghl_version_conversations', '2021-04-15', 'Version header for conversations endpoints'),
  ('ghl_version_calendars',     '2021-04-15', 'Version header for calendar free-slots and appointment endpoints'),
  ('admin_key',                 md5(random()::text || clock_timestamp()::text), 'Key for the admin webhooks (onboarding, DBR upload). Read it with: SELECT value FROM lce.settings WHERE key = ''admin_key'';'),
  ('ghl_cf_value_key',          'field_value', 'Property name for custom field values in contact create/update. GHL docs now show fieldValue; field_value is the long-standing working key. Switch here if GHL ever rejects one of them.'),
  ('llm_api_base',              'https://api.anthropic.com', 'Anthropic API base URL'),
  ('default_model',             'claude-haiku-4-5-20251001', 'Default Claude model when a client has none set'),
  ('alert_webhook_url',         '', 'Optional Slack/Discord/Teams incoming webhook for error alerts'),
  ('reply_debounce_seconds',    '20', 'Wait before answering so a burst of messages gets one reply'),
  ('max_ai_replies_24h',        '8', 'After this many AI replies in 24h the contact is handed to a human');

-- One row per client (GHL sub-account). Filled by the LCE-06 onboarding workflow.
CREATE TABLE lce.clients (
  location_id          text PRIMARY KEY,           -- GHL sub-account (location) id
  client_slug          text UNIQUE NOT NULL,       -- short name, e.g. sunpeak-solar
  status               text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','offboarded')),
  business_name        text NOT NULL,
  industry             text NOT NULL,
  timezone             text NOT NULL DEFAULT 'Australia/Sydney',
  ghl_token            text NOT NULL,              -- Private Integration Token for this sub-account
  webhook_secret       text NOT NULL,              -- must match GHL custom value "LCE Webhook Secret"
  ai_enabled           boolean NOT NULL DEFAULT true,
  ai_model             text,                       -- null = settings.default_model
  ai_agent_name        text NOT NULL DEFAULT 'Sam',
  owner_name           text,
  business_phone       text,
  booking_link         text,
  service_area         text,
  business_hours       text NOT NULL DEFAULT 'Mon-Fri 7:30am-5pm, Sat 8am-12pm',
  business_context     text NOT NULL,              -- services, FAQs, what we do / don't do
  qualification_rules  jsonb NOT NULL DEFAULT '{}'::jsonb, -- ideal lead, hot signals, disqualifiers
  handoff_rules        text,                       -- extra client-specific "always hand to a human" cases
  pipeline_id          text,
  stage_map            jsonb NOT NULL DEFAULT '{}'::jsonb, -- {"new_lead": "<stageId>", ...}
  custom_field_map     jsonb NOT NULL DEFAULT '{}'::jsonb, -- {"lce_ai_score": "<fieldId>", ...}
  calendar_id          text,
  appointment_minutes  int  NOT NULL DEFAULT 60,
  handoff_user_id      text,                       -- GHL user id that gets handoff tasks
  default_channel      text NOT NULL DEFAULT 'SMS',
  dbr_daily_cap        int  NOT NULL DEFAULT 100,  -- max reactivation contacts released per day
  dbr_batch_size       int  NOT NULL DEFAULT 20,   -- released per run (runs every 30 min in business hours)
  outbound_webhook_url text,                       -- optional: push won jobs to ServiceM8/Tradify/simPRO/Zapier
  onboarding_report    jsonb,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now()
);

-- Every inbound webhook and what the engine did with it (audit trail).
CREATE TABLE lce.events (
  id           bigserial PRIMARY KEY,
  location_id  text,
  contact_id   text,
  workflow     text NOT NULL,
  event_type   text NOT NULL,
  status       text NOT NULL DEFAULT 'ok',
  detail       jsonb,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_loc_time ON lce.events (location_id, created_at DESC);

-- Every AI decision, for QA review and cost tracking.
CREATE TABLE lce.ai_decisions (
  id            bigserial PRIMARY KEY,
  location_id   text NOT NULL,
  contact_id    text NOT NULL,
  kind          text NOT NULL,          -- qualify | reply | nudge
  inbound_text  text,
  intent        text,
  confidence    numeric,
  action        text,
  reply_text    text,
  guardrail     text,                   -- which guardrail changed the AI's decision, if any
  model         text,
  tokens_in     int,
  tokens_out    int,
  raw           jsonb,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ai_decisions_loc_time ON lce.ai_decisions (location_id, created_at DESC);
CREATE INDEX ai_decisions_contact ON lce.ai_decisions (location_id, contact_id, created_at DESC);

-- Idempotency: one AI answer per inbound message, even if GHL fires the webhook twice
-- or the lead sends three texts in a row.
CREATE TABLE lce.processed_messages (
  location_id  text NOT NULL,
  message_id   text NOT NULL,
  contact_id   text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (location_id, message_id)
);

-- Database reactivation queue. Old leads are loaded here, then released to GHL in small batches.
CREATE TABLE lce.dbr_queue (
  id              bigserial PRIMARY KEY,
  location_id     text NOT NULL REFERENCES lce.clients(location_id),
  batch_label     text NOT NULL,
  first_name      text,
  last_name       text,
  phone           text,
  email           text,
  suburb          text,
  postcode        text,
  last_service    text,
  last_job_date   text,
  quote_value     text,
  notes           text,
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','released','skipped','error')),
  skip_reason     text,
  ghl_contact_id  text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  released_at     timestamptz
);
CREATE INDEX dbr_pending ON lce.dbr_queue (location_id, status, id);
CREATE UNIQUE INDEX dbr_unique_phone ON lce.dbr_queue (location_id, batch_label, phone) WHERE phone IS NOT NULL AND phone <> '';

-- Errors caught by LCE-99.
CREATE TABLE lce.errors (
  id             bigserial PRIMARY KEY,
  workflow_name  text,
  node_name      text,
  message        text,
  execution_id   text,
  execution_url  text,
  created_at     timestamptz NOT NULL DEFAULT now()
);

-- Handy views for QA and client reporting
CREATE VIEW lce.v_daily_summary AS
SELECT c.client_slug,
       date_trunc('day', d.created_at AT TIME ZONE c.timezone) AS day,
       count(*) FILTER (WHERE d.kind = 'qualify')                       AS leads_qualified,
       count(*) FILTER (WHERE d.kind = 'reply')                         AS ai_replies,
       count(*) FILTER (WHERE d.action = 'book')                        AS ai_bookings,
       count(*) FILTER (WHERE d.action = 'handoff')                     AS handoffs,
       count(*) FILTER (WHERE d.guardrail IS NOT NULL)                  AS guardrail_hits,
       coalesce(sum(d.tokens_in),0)                                     AS tokens_in,
       coalesce(sum(d.tokens_out),0)                                    AS tokens_out
FROM lce.ai_decisions d
JOIN lce.clients c USING (location_id)
GROUP BY 1, 2;
