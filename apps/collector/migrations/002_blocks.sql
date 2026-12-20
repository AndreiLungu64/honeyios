-- An IP is blocked for a while after it is labelled an AI agent.
CREATE TABLE blocks (
  id          serial PRIMARY KEY,
  ip          text NOT NULL,
  reason      text,
  session_id  uuid,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL,
  released_at timestamptz
);
CREATE INDEX blocks_ip ON blocks (ip);

-- An active block is live: not expired and not released by hand.
CREATE VIEW active_blocks AS
  SELECT DISTINCT ON (ip) ip, reason, session_id, created_at, expires_at
  FROM blocks
  WHERE released_at IS NULL AND expires_at > now()
  ORDER BY ip, expires_at DESC;

-- Connections the sensor refused because the source IP was blocked.
CREATE TABLE blocked_attempts (
  id        bigserial PRIMARY KEY,
  ip        text NOT NULL,
  protocol  text,
  ts        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX blocked_attempts_ip ON blocked_attempts (ip, ts);
