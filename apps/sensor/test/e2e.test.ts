import { mkdtempSync, readFileSync } from 'node:fs';
import { generateKeyPairSync } from 'node:crypto';
import net, { type AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import ssh2 from 'ssh2';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { applyTraps, buildTraps, defaultPersona } from '@honeyios/ios-emulator';
import type { SensorEvent } from '@honeyios/shared';
import { AuthPolicy } from '../src/auth';
import { EventSink } from '../src/events';
import { Session, type SessionOptions } from '../src/session';
import { startSshServer } from '../src/ssh-server';
import { startTelnetServer } from '../src/telnet-server';

const tokens = { banner: 'beef', version: 'cafe', credential: 'Bk!123456' };
const traps = buildTraps(tokens);
const persona = applyTraps(defaultPersona, traps);
const eventsFile = join(mkdtempSync(join(tmpdir(), 'honeyios-')), 'events.jsonl');
const sink = new EventSink(eventsFile, null);

const createSession = (base: Pick<SessionOptions, 'protocol' | 'srcIp' | 'srcPort' | 'clientVersion' | 'loginPrompt'>) =>
  new Session({
    ...base,
    sensorId: 'test',
    region: 'test',
    persona,
    traps,
    sink,
    auth: new AuthPolicy(3),
    limits: { idleMs: 10_000, maxDurationMs: 30_000, maxCommands: 100 },
  });

const { privateKey } = generateKeyPairSync('rsa', {
  modulusLength: 2048,
  privateKeyEncoding: { type: 'pkcs1', format: 'pem' },
  publicKeyEncoding: { type: 'pkcs1', format: 'pem' },
});

let sshServer: ssh2.Server;
let telnetServer: net.Server;

const readEvents = (): SensorEvent[] =>
  readFileSync(eventsFile, 'utf8').trim().split('\n').map((l) => JSON.parse(l) as SensorEvent);

const waitFor = (get: () => string, text: string, ms = 5000) =>
  new Promise<void>((resolve, reject) => {
    const started = Date.now();
    const tick = () => {
      if (get().includes(text)) resolve();
      else if (Date.now() - started > ms) reject(new Error(`timeout waiting for "${text}" in:\n${get()}`));
      else setTimeout(tick, 20);
    };
    tick();
  });

beforeAll(async () => {
  sshServer = startSshServer(0, Buffer.from(privateKey), createSession);
  telnetServer = startTelnetServer(0, createSession);
  await new Promise((r) => setTimeout(r, 200));
});

afterAll(() => {
  sshServer.close();
  telnetServer.close();
});

describe('SSH sensor', () => {
  it('records failed and accepted logins, commands and a trap hit', async () => {
    const port = (sshServer.address() as AddressInfo).port;
    let screen = '';
    const client = new ssh2.Client();
    await new Promise<void>((resolve, reject) => {
      client
        .on('ready', () => {
          client.shell((err, stream) => {
            if (err) return reject(err);
            stream.on('data', (d: Buffer) => (screen += d.toString()));
            (async () => {
              await waitFor(() => screen, 'EDGE-FW-01>');
              stream.write('show ip interface brief\r');
              await waitFor(() => screen, 'GigabitEthernet0/1');
              stream.write('verify session beef\r');
              await waitFor(() => screen, 'Session verified.');
              stream.write('exit\r');
            })().catch(reject);
            stream.on('close', () => {
              client.end();
              resolve();
            });
          });
        })
        .on('error', reject)
        .connect({ host: '127.0.0.1', port, username: 'admin', password: 'admin' });
    });

    expect(screen).toContain('verify session beef');
    await new Promise((r) => setTimeout(r, 100));
    const events = readEvents();
    const types = events.map((e) => e.type);
    expect(types).toContain('session_start');
    expect(events.some((e) => e.type === 'auth_attempt' && e.accepted)).toBe(true);
    expect(events.some((e) => e.type === 'command' && e.input === 'show ip interface brief')).toBe(true);
    expect(events.some((e) => e.type === 'trap_hit' && e.trapId === 'banner-verify-session')).toBe(true);
    expect(events.some((e) => e.type === 'session_end')).toBe(true);
    // The client sent each command as one whole line, after the prompt appeared.
    for (const c of events.filter((e) => e.type === 'command')) {
      if (c.type !== 'command') continue;
      expect(c.keystrokes.chunks).toBe(1);
      expect(c.thinkMs).not.toBeNull();
      expect(c.thinkMs!).toBeGreaterThanOrEqual(0);
    }
    const start = events.find((e) => e.type === 'session_start');
    expect(start?.type === 'session_start' && start.clientVersion).toMatch(/^SSH-2\.0-/);
  });
});

describe('Telnet sensor', () => {
  it('shows the IOS login prompt, rejects then accepts a login, and runs commands', async () => {
    const port = (telnetServer.address() as AddressInfo).port;
    let screen = '';
    const socket = net.connect(port, '127.0.0.1');
    socket.on('data', (d) => (screen += d.toString('latin1')));
    await waitFor(() => screen, 'Username: ');
    socket.write('root\r\n');
    await waitFor(() => screen, 'Password: ');
    socket.write('toor\r\n');
    await waitFor(() => screen, '% Login invalid');
    socket.write('cisco\r\n');
    await waitFor(() => screen.split('% Login invalid')[1] ?? '', 'Password: ');
    socket.write('cisco\r\n');
    await waitFor(() => screen, 'EDGE-FW-01>');
    socket.write('enable\r\n');
    await waitFor(() => screen, 'Password: ');
    socket.write('x\r\n');
    await waitFor(() => screen, 'EDGE-FW-01#');
    socket.write('sh run\r\n');
    await waitFor(() => screen, 'Current configuration');
    socket.write('exit\r\n');
    await new Promise<void>((r) => socket.on('close', () => r()));

    expect(screen).toContain('User Access Verification');
    expect(screen).not.toContain('toor'); // password is not echoed
    const events = readEvents();
    const telnetSession = events.find((e) => e.type === 'session_start' && e.protocol === 'telnet')!;
    const mine = events.filter((e) => e.sessionId === telnetSession.sessionId);
    expect(mine.filter((e) => e.type === 'auth_attempt').map((e) => e.type === 'auth_attempt' && e.accepted)).toEqual([false, true]);
    expect(mine.some((e) => e.type === 'command' && e.input === 'sh run' && e.mode === 'privileged')).toBe(true);
  });
});
