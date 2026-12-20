import { createServer } from 'node:http';
import express from 'express';
import { WebSocketServer, WebSocket } from 'ws';
import { EventBatch } from '@honeyios/shared';
import { z } from 'zod';
import { runAttack } from '@honeyios/attacker';
import { collectorConfig } from './config';
import { pool } from './db';
import { activeBlocks, blockSession } from './blocks';
import { classifySession, storeEvents } from './store';

const app = express();
app.use(express.json({ limit: '2mb' }));

const server = createServer(app);
const wss = new WebSocketServer({ server, path: '/ws' });

function broadcast(message: unknown): void {
  const text = JSON.stringify(message);
  for (const ws of wss.clients) if (ws.readyState === WebSocket.OPEN) ws.send(text);
}

app.post('/ingest/events', async (req, res) => {
  if (!collectorConfig.ingestToken || req.headers.authorization !== `Bearer ${collectorConfig.ingestToken}`) {
    return res.status(401).json({ error: 'unauthorized' });
  }
  const parsed = EventBatch.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: parsed.error.issues.slice(0, 5) });

  const client = await pool.connect();
  try {
    const fresh = await storeEvents(client, parsed.data.events);
    if (fresh.length > 0) broadcast({ type: 'events', events: fresh });
    for (const e of fresh.filter((x) => x.type === 'session_end')) {
      const verdict = await classifySession(client, e.sessionId);
      broadcast({ type: 'label', sessionId: e.sessionId, ...verdict });
      // An AI agent earns an automatic, temporary block of its source IP.
      if (verdict.label === 'ai_agent') {
        const block = await blockSession(client, e.sessionId, 'classified as AI agent');
        if (block) broadcast({ type: 'block', ...block });
      }
    }
    res.json({ accepted: parsed.data.events.length, new: fresh.length });
  } catch (err) {
    console.error('[ingest]', err);
    res.status(500).json({ error: 'storage failed' });
  } finally {
    client.release();
  }
});

app.get('/api/sessions', async (req, res) => {
  const limit = Math.min(Number(req.query.limit ?? 100), 1000);
  const { rows } = await pool.query(
    `SELECT s.*, (SELECT count(*) FROM events e WHERE e.session_id = s.id AND e.type = 'command')::int AS command_count
     FROM sessions s ORDER BY started_at DESC NULLS LAST LIMIT $1`,
    [limit],
  );
  res.json(rows);
});

app.get('/api/sessions/:id', async (req, res) => {
  const session = await pool.query('SELECT * FROM sessions WHERE id = $1', [req.params.id]);
  if (session.rowCount === 0) return res.status(404).json({ error: 'not found' });
  const events = await pool.query('SELECT payload FROM events WHERE session_id = $1 ORDER BY ts, received_at', [req.params.id]);
  res.json({ session: session.rows[0], events: events.rows.map((r) => r.payload) });
});

// The sensor polls this to learn which IPs to refuse.
app.get('/ingest/blocklist', async (req, res) => {
  if (!collectorConfig.ingestToken || req.headers.authorization !== `Bearer ${collectorConfig.ingestToken}`) {
    return res.status(401).json({ error: 'unauthorized' });
  }
  const blocks = await activeBlocks(pool);
  res.json({ ips: blocks.map((b) => b.ip), blocks });
});

// The sensor reports each connection it refused because the IP was blocked.
const BlockedReport = z.object({ ip: z.string(), protocol: z.string() });
app.post('/ingest/blocked', async (req, res) => {
  if (!collectorConfig.ingestToken || req.headers.authorization !== `Bearer ${collectorConfig.ingestToken}`) {
    return res.status(401).json({ error: 'unauthorized' });
  }
  const parsed = BlockedReport.safeParse(req.body);
  if (!parsed.success) return res.status(400).json({ error: 'bad report' });
  await pool.query('INSERT INTO blocked_attempts (ip, protocol) VALUES ($1, $2)', [parsed.data.ip, parsed.data.protocol]);
  broadcast({ type: 'blocked_attempt', ip: parsed.data.ip, protocol: parsed.data.protocol, ts: new Date().toISOString() });
  res.json({ ok: true });
});

app.get('/api/blocks', async (_req, res) => {
  const blocks = await activeBlocks(pool);
  const counts = await pool.query<{ ip: string; attempts: number }>(
    `SELECT ip, count(*)::int AS attempts FROM blocked_attempts WHERE ts > now() - interval '1 hour' GROUP BY ip`,
  );
  const byIp = new Map(counts.rows.map((r) => [r.ip, r.attempts]));
  res.json(blocks.map((b) => ({ ...b, refused_attempts: byIp.get(b.ip) ?? 0 })));
});

app.get('/api/stats', async (_req, res) => {
  const { rows } = await pool.query(
    `SELECT coalesce(label, 'pending') AS label, count(*)::int AS sessions FROM sessions GROUP BY 1 ORDER BY 2 DESC`,
  );
  res.json(rows);
});

// --- Live demo controls (local use) ---

// Launch the LLM attacker against the honeypot and stream its steps to the dashboard.
let attackRunning = false;
app.post('/api/attack/start', async (_req, res) => {
  if (attackRunning) return res.status(409).json({ error: 'an attack is already running' });
  attackRunning = true;
  broadcast({ type: 'attack', event: { type: 'started' } });

  // Each launch is a fresh attack: release any existing block so the attacker can
  // reach the honeypot, then give the sensor time to refresh its block list before connecting.
  await pool.query('UPDATE blocks SET released_at = now() WHERE released_at IS NULL');
  broadcast({ type: 'block-released' });
  res.json({ started: true });

  setTimeout(() => {
    void runAttack((event) => broadcast({ type: 'attack', event }))
      .catch((err: Error) => broadcast({ type: 'attack', event: { type: 'error', message: err.message } }))
      .finally(() => {
        attackRunning = false;
        broadcast({ type: 'attack', event: { type: 'finished' } });
      });
  }, 2000);
});

// Clear all sessions, events and blocks so the demo can be run again.
app.post('/api/demo/reset', async (_req, res) => {
  await pool.query('TRUNCATE events, ground_truth, sessions, blocks, blocked_attempts');
  broadcast({ type: 'reset' });
  res.json({ ok: true });
});

app.get('/health', (_req, res) => res.json({ ok: true }));

server.listen(collectorConfig.port, () => console.log(`[collector] listening on port ${collectorConfig.port}`));
