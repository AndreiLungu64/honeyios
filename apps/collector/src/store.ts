import type pg from 'pg';
import type { SensorEvent } from '@honeyios/shared';
import { classify, computeFeatures, type Verdict } from './classifier';

// Writes a batch of events. Returns only the events that were new, so a batch
// re-sent by a sensor (at-least-once delivery) changes nothing the second time.
export async function storeEvents(client: pg.PoolClient, events: SensorEvent[]): Promise<SensorEvent[]> {
  const fresh: SensorEvent[] = [];
  await client.query('BEGIN');
  try {
    for (const e of events) {
      const { rowCount } = await client.query(
        `INSERT INTO events (event_id, session_id, sensor_id, type, ts, payload)
         VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (event_id) DO NOTHING`,
        [e.eventId, e.sessionId, e.sensorId, e.type, e.ts, JSON.stringify(e)],
      );
      if (rowCount === 0) continue;
      fresh.push(e);

      if (e.type === 'session_start') {
        await client.query(
          `INSERT INTO sessions (id, sensor_id, region, protocol, src_ip, src_port, client_version, started_at)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
           ON CONFLICT (id) DO UPDATE SET region = $3, protocol = $4, src_ip = $5, src_port = $6, client_version = $7, started_at = $8`,
          [e.sessionId, e.sensorId, e.region, e.protocol, e.srcIp, e.srcPort, e.clientVersion, e.ts],
        );
      } else if (e.type === 'session_end') {
        await client.query(
          `INSERT INTO sessions (id, sensor_id, ended_at, end_reason, login_success)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (id) DO UPDATE SET ended_at = $3, end_reason = $4, login_success = $5`,
          [e.sessionId, e.sensorId, e.ts, e.reason, e.loginSuccess],
        );
      }
    }
    await client.query('COMMIT');
  } catch (err) {
    await client.query('ROLLBACK');
    throw err;
  }
  return fresh;
}

export async function classifySession(client: pg.PoolClient, sessionId: string): Promise<Verdict> {
  const { rows } = await client.query<{ payload: SensorEvent }>(
    'SELECT payload FROM events WHERE session_id = $1 ORDER BY ts, received_at',
    [sessionId],
  );
  const features = computeFeatures(rows.map((r) => r.payload));
  const verdict = classify(features);
  await client.query(
    `UPDATE sessions SET label = $2, label_confidence = $3, label_reasons = $4, features = $5, classified_at = now() WHERE id = $1`,
    [sessionId, verdict.label, verdict.confidence, JSON.stringify(verdict.reasons), JSON.stringify(features)],
  );
  return verdict;
}
