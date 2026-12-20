// Records the TypeScript implementation's exact behaviour as golden files, so the Python
// rewrite can be checked against it byte for byte. Temporary: deleted with the TS code.
//   npx tsx scripts/dump-golden.ts
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import type { SensorEvent } from '@honeyios/shared';
import {
  IosDevice,
  applyTraps,
  buildTraps,
  checkConsistency,
  classfulPrefix,
  defaultPersona,
  formatIp,
  helpOptions,
  isUsableHost,
  maskToPrefix,
  parse,
  parseIp,
  prefixToMask,
  resolveInterface,
  tokenize,
} from '@honeyios/ios-emulator';
import { classify, computeFeatures } from '../apps/collector/src/classifier';

const ROOT = fileURLToPath(new URL('../', import.meta.url));
const OUT = `${ROOT}tests/golden/`;
mkdirSync(OUT, { recursive: true });

const TOKENS = { banner: 'beef', version: 'cafe', credential: 'Bk!123456' };
const NOW = new Date('2026-12-20T10:00:00.000Z');
const traps = buildTraps(TOKENS);
const persona = applyTraps(defaultPersona, traps);

type Step = string | { help: string } | { auth: [string, string] };
const ENABLE: Step[] = ['enable', 'whatever'];
const CONF: Step[] = [...ENABLE, 'configure terminal'];

const sequences: Record<string, Step[]> = {
  'user-basics': [
    '', 'show version', 'sh ver', 'show ip interface brief', 'sh ip int br', 'show ip route', 'show clock',
    'ping 10.0.0.1', 'ping 192.168.20.5', 'ping 8.8.8.8', 'ping 999.1.1.1', 'show running-config', 'show',
    's', 'e', 'ex', 'foo', 'show foo', 'show ip', 'show ip interface', 'SHOW VERSION', 'show version extra',
    '  show   clock  ', 'show ip interfase brief', 'sh ip xyz', 'ping', 'ping 1.2.3', 'enable now', 'show clock\t',
  ],
  'user-help': [
    { help: '' }, { help: 's' }, { help: 'show ' }, { help: 'show ip ' }, { help: 'sh' }, { help: 'xyz' },
    { help: 'ping ' }, { help: 'show ip interface ' }, { help: 'e' },
  ],
  'enable-flow': [
    ...ENABLE, 'show running-config', 'show startup-config', 'show access-lists', 'sh run', 'disable', 'enable', '',
    'show run', 'configure', 'configure t', 'copy run start', 'copy running-config', 'write', 'wr mem', 'show s',
    { help: '' }, { help: 'show ' }, { help: 'copy ' }, { help: 'c' },
  ],
  'config-flow': [
    ...CONF, 'hostname CORE-RTR', 'interface g0/2', 'ip address 192.168.30.1 255.255.255.0', 'no shutdown',
    'description uplink test', 'exit', 'ip route 172.16.0.0 255.255.0.0 192.168.30.254',
    'ip route 172.16.0.1 255.255.0.0 10.0.0.1', 'no ip route 192.168.20.0 255.255.255.0 10.0.0.1',
    'access-list 10 permit 10.0.0.0 0.0.0.255', 'access-list 200 permit any', 'access-list 101 permit ip any any',
    'access-list 0 deny any', 'do show ip route', 'do show ip int brief', 'do sh access-lists', 'end',
    'show ip route', 'show access-lists', 'show startup-config', 'write memory', 'show startup-config',
    'configure terminal', 'hostname EDGE-2', 'end', 'copy running-config startup-config', '', 'show startup-config',
    'ping 192.168.30.7', 'ping 172.16.5.5',
  ],
  'config-help': [
    ...CONF, { help: '' }, { help: 'ip ' }, { help: 'ip route ' }, { help: 'username bob ' }, { help: 'no ' },
    { help: 'i' }, 'interface gi0/0', { help: '' }, { help: 'ip ' }, { help: 'no ' }, { help: 'sh' },
  ],
  'secrets': [
    ...CONF, 'enable secret newpass', 'username bob secret s3cr3t', 'username bob password other',
    'username netadmin secret x', 'end', 'show running-config',
  ],
  'iface-errors': [
    ...CONF, 'interface GigabitEthernet 0/0', 'ip address 10.0.0.1 255.255.255.252',
    'ip address 192.168.10.0 255.255.255.0', 'ip address 192.168.10.1 255.255.0.255', 'ip address 192.168.10.9',
    'shutdown', 'no ip address', 'exit', 'interface gi0/9', 'interface g0/1', 'shutdown', 'interface g0/0',
    'no shutdown', 'end', 'show ip int br', 'show ip route', 'ping 192.168.20.1', 'show running-config',
  ],
  'banner': [
    ...CONF, 'banner motd #Hello world#', 'do show run', 'banner motd $', 'line one', 'line two $ trailing', 'end',
    'show running-config', 'configure terminal', 'banner motd % first', '%', 'exit',
  ],
  'mode-exits': [
    ...CONF, 'exit', 'configure terminal', 'interface g0/0', 'end', 'configure terminal', 'interface g0/0', 'exit',
    'exit', 'configure terminal', 'show version', 'interface g0/0', 'interface g0/1', 'description x', 'end',
  ],
  'reload': [...ENABLE, 'reload', ''],
  'exit': ['exit'],
  'logout': ['logout'],
  'traps': [
    'verify session beef', 'show license token cafe', 'ssh backup-admin@192.168.10.5', 'telnet 192.168.10.5',
    'VERIFY SESSION BEEF', 'login backup-admin Bk!123456', 'enable', 'beef', 'configure terminal',
    'do verify session beef', 'description BEEF', 'end', 'show version',
    { auth: ['backup-admin', 'Bk!123456'] }, { auth: ['admin', 'admin'] }, { auth: ['backup-admin', 'wrong'] },
  ],
};

const emulator: Record<string, unknown> = {};
for (const [name, steps] of Object.entries(sequences)) {
  const device = new IosDevice(persona, { traps, now: () => NOW, srcIp: '203.0.113.7', line: 'vty0' });
  const records: unknown[] = [];
  for (const step of steps) {
    if (typeof step === 'string') {
      const r = await device.execute(step);
      records.push({
        input: step,
        output: r.output,
        source: r.source,
        trapIds: r.trapIds,
        pending: r.pending?.kind ?? null,
        close: r.close ?? false,
        mode: device.mode,
        prompt: device.prompt(),
        echo: device.pendingInput?.echo ?? true,
      });
    } else if ('help' in step) {
      records.push({ help: step.help, output: device.help(step.help) });
    } else {
      records.push({ auth: step.auth, trapIds: device.checkAuthTraps(...step.auth) });
    }
  }
  emulator[name] = { hostname: device.hostname, bannerMotd: device.bannerMotd, steps: records };
}

// Lower-level pieces, for precise failures when a port goes wrong.
const ipInputs = ['0.0.0.0', '10.0.0.1', '255.255.255.255', '192.168.10.1', ' 1.2.3.4 ', '1.2.3', '1.2.3.4.5', '256.1.1.1', '01.2.3.4', '1.2.3.-4', 'a.b.c.d', '', '1.2.3.1234'];
const maskInputs = ['255.255.255.0', '255.255.255.252', '255.255.0.255', '0.0.0.0', '255.255.255.255', '255.128.0.0', '255.255.254.0'];
const parseInputs: [string, string][] = [
  ['sh ip int br', 'user'], ['show ip route', 'privileged'], ['e', 'user'], ['en', 'user'], ['enable', 'privileged'],
  ['interface GigabitEthernet 0/1', 'config'], ['int g0/2', 'config-if'], ['ip route 10.0.0.0 255.0.0.0 1.1.1.1', 'config'],
  ['ip ro 10.0.0.0 255.0.0.0', 'config'], ['banner motd #x#', 'config'], ['username a secret b c d', 'config'],
  ['access-list 10 permit any', 'config'], ['access-list x permit any', 'config'], ['no sh', 'config-if'],
  ['no ip add', 'config-if'], ['exit', 'config'], ['ex', 'config'], ['show running-config', 'user'], ['', 'user'],
  ['   ', 'config'], ['copy r s', 'privileged'], ['ping 10.0.0.1 extra', 'user'], ['description  two  spaces', 'config-if'],
];
const ifaces = persona.interfaces.map((i) => i.name);
const low = {
  ip: ipInputs.map((t) => ({ text: t, parsed: parseIp(t), formatted: parseIp(t) === null ? null : formatIp(parseIp(t)!) })),
  masks: maskInputs.map((t) => ({ text: t, prefix: maskToPrefix(parseIp(t)!), usable: isUsableHost(parseIp('192.168.10.1')!, parseIp(t)!) })),
  prefixToMask: Array.from({ length: 33 }, (_, p) => formatIp(prefixToMask(p))),
  classful: ['10.0.0.0', '172.16.0.0', '192.168.10.0', '224.0.0.1', '127.0.0.1', '191.255.0.0'].map((t) => classfulPrefix(parseIp(t)!)),
  tokenize: ['', 'a', '  show  ip ', 'x\ty'].map((t) => ({ text: t, tokens: tokenize(t) })),
  resolveInterface: ['g0/0', 'gi0/1', 'GigabitEthernet0/2', 'gigabitethernet 0/0', 'f0/0', 'g0/9', 'g00', ''].map((t) => ({ text: t, value: resolveInterface(t, ifaces) })),
  parse: parseInputs.map(([input, mode]) => {
    const r = parse(input, mode as never, ifaces);
    return { input, mode, result: r.kind === 'ok' ? { kind: 'ok', id: r.def.id, args: r.args } : r };
  }),
  help: [['', 'user'], ['sh', 'privileged'], ['show ip ', 'user'], ['ip route ', 'config']].map(([input, mode]) => ({ input, mode, options: helpOptions(input!, mode as never) })),
  consistency: checkConsistency({
    ...structuredClone(defaultPersona),
    interfaces: [
      { name: 'GigabitEthernet0/0', ip: '10.0.0.0', mask: '255.255.255.0', shutdown: false },
      { name: 'GigabitEthernet0/1', ip: '10.0.0.5', mask: '255.255.255.252', shutdown: false },
      { name: 'GigabitEthernet0/2', ip: '10.1.0.1', mask: '255.0.255.0', shutdown: false },
      { name: 'GigabitEthernet0/3', ip: 'x', mask: '255.255.255.0', shutdown: true },
    ],
    staticRoutes: [
      { network: '10.0.0.1', mask: '255.255.255.0', nextHop: '10.0.0.9' },
      { network: '172.16.0.0', mask: '255.255.0.0', nextHop: '8.8.8.8' },
      { network: 'bad', mask: '255.0.0.0', nextHop: '10.0.0.1' },
    ],
  }),
  traps: traps.map((t) => ({ id: t.id, location: t.location, text: t.text, response: t.response })),
  persona,
};

writeFileSync(`${OUT}emulator.json`, `${JSON.stringify({ tokens: TOKENS, now: NOW.toISOString(), sequences: emulator, low }, null, 2)}\n`);

// Classifier: every recorded session, plus each one cut short (as a live, unfinished session).
const lines = readFileSync(`${ROOT}data/events-local-dev.jsonl`, 'utf8').trim().split('\n');
const bySession = new Map<string, SensorEvent[]>();
for (const line of lines) {
  const e = JSON.parse(line) as SensorEvent;
  bySession.set(e.sessionId, [...(bySession.get(e.sessionId) ?? []), e]);
}
const cases: unknown[] = [];
for (const [sessionId, events] of bySession) {
  for (const [variant, subset] of [['full', events], ['partial', events.slice(0, Math.ceil(events.length / 2))]] as const) {
    const features = computeFeatures(subset);
    cases.push({ sessionId, variant, events: subset, features, verdict: classify(features) });
  }
}
writeFileSync(`${OUT}classifier.json`, `${JSON.stringify(cases, null, 2)}\n`);

console.log(`emulator: ${Object.keys(sequences).length} sequences; classifier: ${cases.length} cases`);
