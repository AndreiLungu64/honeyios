-- Raw events, exactly as sensors sent them. event_id makes ingestion idempotent.
CREATE TABLE events (
  event_id     uuid PRIMARY KEY,
  session_id   uuid NOT NULL,
  sensor_id    text NOT NULL,
  type         text NOT NULL,
  ts           timestamptz NOT NULL,
  payload      jsonb NOT NULL,
  received_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_session_ts ON events (session_id, ts);
CREATE INDEX events_type_ts ON events (type, ts);

-- One row per connection, kept up to date from the events, plus the classifier's verdict.
CREATE TABLE sessions (
  id                uuid PRIMARY KEY,
  sensor_id         text NOT NULL,
  region            text,
  protocol          text,
  src_ip            text,
  src_port          integer,
  client_version    text,
  started_at        timestamptz,
  ended_at          timestamptz,
  end_reason        text,
  login_success     boolean,
  label             text,
  label_confidence  real,
  label_reasons     jsonb,
  features          jsonb,
  classified_at     timestamptz
);
CREATE INDEX sessions_started ON sessions (started_at DESC);
CREATE INDEX sessions_label ON sessions (label);

-- Ground truth for controlled experiments (who really ran the session), kept apart from the classifier output.
CREATE TABLE ground_truth (
  session_id   uuid PRIMARY KEY REFERENCES sessions (id),
  label        text NOT NULL,
  scenario     text,
  notes        text
);
