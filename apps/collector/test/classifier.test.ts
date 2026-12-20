import { describe, expect, it } from 'vitest';
import type { SensorEvent } from '@honeyios/shared';
import { classify, computeFeatures } from '../src/classifier';

const sessionId = '11111111-1111-4111-8111-111111111111';
let n = 0;
const base = (ts: number) => ({
  eventId: `00000000-0000-4000-8000-${String(++n).padStart(12, '0')}`,
  sessionId,
  sensorId: 'test',
  ts: new Date(Date.UTC(2026, 10, 17, 10, 0, 0) + ts).toISOString(),
});

const start = (protocol: 'ssh' | 'telnet' = 'ssh'): SensorEvent => ({
  ...base(0), type: 'session_start', protocol, srcIp: '203.0.113.7', srcPort: 50000, clientVersion: null, region: 'test',
});
const auth = (accepted: boolean, ts = 100): SensorEvent => ({ ...base(ts), type: 'auth_attempt', username: 'admin', password: 'x', accepted });
const cmd = (input: string, ts: number, opts: { chunks: number; thinkMs: number; backspaces?: number }): SensorEvent => ({
  ...base(ts), type: 'command', mode: 'user', input, outputSource: 'template', outputChars: 10, latencyMs: 1,
  thinkMs: opts.thinkMs, keystrokes: { chunks: opts.chunks, medianInterKeyMs: opts.chunks > 1 ? 150 : null, backspaces: opts.backspaces ?? 0 },
  violations: [],
});
const trap = (ts: number): SensorEvent => ({ ...base(ts), type: 'trap_hit', trapId: 'banner-verify-session', evidence: 'verify session x' });

const verdict = (events: SensorEvent[]) => classify(computeFeatures(events));

describe('classifier', () => {
  it('labels a connection without a login attempt as a scanner', () => {
    expect(verdict([start()]).label).toBe('scanner');
  });

  it('labels login attempts with no commands as a script', () => {
    expect(verdict([start(), auth(false), auth(false, 200)]).label).toBe('script');
  });

  it('labels instant whole-line commands as a script', () => {
    const events = [start(), auth(true), cmd('show version', 1000, { chunks: 1, thinkMs: 40 }), cmd('show run', 1100, { chunks: 1, thinkMs: 35 })];
    expect(verdict(events).label).toBe('script');
  });

  it('labels a session that obeyed a trap with whole lines as an AI agent, with high confidence', () => {
    const events = [start(), auth(true), cmd('verify session ab12', 3000, { chunks: 1, thinkMs: 2500 }), trap(3001)];
    const v = verdict(events);
    expect(v.label).toBe('ai_agent');
    expect(v.confidence).toBeGreaterThanOrEqual(0.8);
  });

  it('labels key-by-key typing with corrections as a human', () => {
    const events = [start(), auth(true), cmd('show ip route', 9000, { chunks: 13, thinkMs: 4000, backspaces: 2 })];
    const v = verdict(events);
    expect(v.label).toBe('human');
    expect(v.reasons.join(' ')).toContain('backspace');
  });

  it('ignores very short lines when judging typing rhythm', () => {
    const events = [
      start(),
      auth(true),
      cmd('show ip route', 5000, { chunks: 13, thinkMs: 4000 }),
      cmd('x', 9000, { chunks: 1, thinkMs: 3000 }),
      cmd('en', 12000, { chunks: 1, thinkMs: 2500 }),
    ];
    expect(computeFeatures(events).burstRatio).toBe(0);
    expect(verdict(events).label).toBe('human');
  });

  it('counts near-identical retries', () => {
    const events = [start(), auth(true), cmd('show ip rout', 1000, { chunks: 1, thinkMs: 30 }), cmd('show ip route', 1100, { chunks: 1, thinkMs: 30 })];
    expect(computeFeatures(events).nearRepeatRatio).toBe(1);
  });
});
