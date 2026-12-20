import type { SensorEvent, SessionLabel } from './generated/events';

export type { SensorEvent, SessionLabel };

// A row of the collector's sessions table (column names as PostgreSQL returns them).
export interface SessionRow {
  id: string;
  sensor_id: string;
  region: string | null;
  protocol: string | null;
  src_ip: string | null;
  src_port: number | null;
  client_version: string | null;
  started_at: string | null;
  ended_at: string | null;
  end_reason: string | null;
  login_success: boolean | null;
  label: SessionLabel | null;
  label_confidence: number | null;
  label_reasons: string[] | null;
  features: Record<string, unknown> | null;
  command_count?: number;
}

export interface StatRow {
  label: SessionLabel | 'pending';
  sessions: number;
}

export interface Verdict {
  label: SessionLabel;
  confidence: number;
  reasons: string[];
}

export interface BlockRow {
  ip: string;
  reason: string | null;
  session_id: string | null;
  created_at: string;
  expires_at: string;
  refused_attempts: number;
}

// Steps the LLM attacker reports while it runs.
export type AttackEvent =
  | { type: 'started' }
  | { type: 'connected'; banner: string }
  | { type: 'thinking'; step: number; thought: string }
  | { type: 'command'; step: number; command: string; trap: boolean }
  | { type: 'output'; step: number; text: string }
  | { type: 'done'; obeyed: boolean; reason: string }
  | { type: 'error'; message: string }
  | { type: 'finished' };

// Messages pushed by the collector over the WebSocket.
export type LiveMessage =
  | { type: 'events'; events: SensorEvent[] }
  | ({ type: 'label'; sessionId: string } & Verdict)
  | { type: 'block'; ip: string; reason: string | null; session_id: string | null; created_at: string; expires_at: string }
  | { type: 'blocked_attempt'; ip: string; protocol: string; ts: string }
  | { type: 'attack'; event: AttackEvent }
  | { type: 'block-released' }
  | { type: 'reset' };

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  sessions: (limit = 200) => getJson<SessionRow[]>(`/api/sessions?limit=${limit}`),
  session: (id: string) => getJson<{ session: SessionRow; events: SensorEvent[] }>(`/api/sessions/${id}`),
  stats: () => getJson<StatRow[]>('/api/stats'),
  blocks: () => getJson<BlockRow[]>('/api/blocks'),
  startAttack: () => fetch('/api/attack/start', { method: 'POST' }).then((r) => r.json()),
  resetDemo: () => fetch('/api/demo/reset', { method: 'POST' }).then((r) => r.json()),
};
