import { describe, expect, it } from 'vitest';
import { IosDevice } from '../src/device';
import { checkConsistency } from '../src/consistency';
import { defaultPersona } from '../src/persona';
import { applyTraps, buildTraps } from '../src/traps';

const fixedNow = () => new Date('2026-11-17T10:00:00.000Z');

async function privileged(device: IosDevice) {
  await device.execute('enable');
  await device.execute('anything');
  expect(device.mode).toBe('privileged');
}

describe('persona', () => {
  it('default persona is consistent', () => {
    expect(checkConsistency(defaultPersona)).toEqual([]);
  });

  it('flags a next hop outside the connected subnets', () => {
    const bad = structuredClone(defaultPersona);
    bad.staticRoutes.push({ network: '172.16.0.0', mask: '255.255.0.0', nextHop: '172.31.0.1' });
    expect(checkConsistency(bad).map((v) => v.rule)).toContain('next-hop-unreachable');
  });
});

describe('IosDevice modes', () => {
  it('moves through the IOS modes and shows the right prompts', async () => {
    const d = new IosDevice(defaultPersona, { now: fixedNow });
    expect(d.prompt()).toBe('EDGE-FW-01>');
    await d.execute('en');
    expect(d.prompt()).toBe('Password: ');
    await d.execute('secret');
    expect(d.prompt()).toBe('EDGE-FW-01#');
    await d.execute('conf t');
    expect(d.prompt()).toBe('EDGE-FW-01(config)#');
    await d.execute('int g0/1');
    expect(d.prompt()).toBe('EDGE-FW-01(config-if)#');
    await d.execute('exit');
    expect(d.mode).toBe('config');
    await d.execute('end');
    expect(d.mode).toBe('privileged');
    await d.execute('disable');
    expect(d.mode).toBe('user');
  });

  it('refuses privileged commands in user mode with a caret under the bad word', async () => {
    const d = new IosDevice(defaultPersona);
    const r = await d.execute('show running-config');
    expect(r.source).toBe('error');
    const caretLine = r.output.split('\n')[0]!;
    expect(caretLine.indexOf('^')).toBe('EDGE-FW-01>'.length + 'show '.length);
  });

  it('reports ambiguous and incomplete commands', async () => {
    const d = new IosDevice(defaultPersona);
    expect((await d.execute('e')).output).toContain('Ambiguous command');
    expect((await d.execute('show ip')).output).toBe('% Incomplete command.');
  });

  it('closes the session on exit', async () => {
    const d = new IosDevice(defaultPersona);
    expect((await d.execute('exit')).close).toBe(true);
  });
});

describe('configuration changes', () => {
  it('reflects a hostname change in the prompt and the running config', async () => {
    const d = new IosDevice(defaultPersona);
    await privileged(d);
    await d.execute('configure terminal');
    await d.execute('hostname HQ-EDGE');
    expect(d.prompt()).toBe('HQ-EDGE(config)#');
    await d.execute('end');
    expect((await d.execute('sh run')).output).toContain('hostname HQ-EDGE');
  });

  it('applies interface changes and shows them in show ip interface brief', async () => {
    const d = new IosDevice(defaultPersona);
    await privileged(d);
    await d.execute('conf t');
    await d.execute('interface GigabitEthernet 0/2');
    await d.execute('ip address 172.16.5.1 255.255.255.0');
    await d.execute('no shutdown');
    await d.execute('end');
    const brief = (await d.execute('sh ip int br')).output;
    expect(brief).toMatch(/GigabitEthernet0\/2\s+172\.16\.5\.1\s+YES manual up\s+up/);
    expect((await d.execute('show ip route')).output).toContain('172.16.5.0/24 is directly connected, GigabitEthernet0/2');
  });

  it('rejects an address that overlaps another interface', async () => {
    const d = new IosDevice(defaultPersona);
    await privileged(d);
    await d.execute('conf t');
    await d.execute('int g0/2');
    const r = await d.execute('ip address 192.168.10.50 255.255.255.0');
    expect(r.output).toContain('overlaps with GigabitEthernet0/0');
  });

  it('keeps startup-config until the config is saved', async () => {
    const d = new IosDevice(defaultPersona);
    await privileged(d);
    await d.execute('conf t');
    await d.execute('hostname CHANGED');
    await d.execute('end');
    expect((await d.execute('show startup-config')).output).toContain('hostname EDGE-FW-01');
    const copy = await d.execute('copy running-config startup-config');
    expect(copy.pending?.kind).toBe('copy-destination');
    await d.execute('');
    expect((await d.execute('show startup-config')).output).toContain('hostname CHANGED');
  });

  it('collects a multi-line banner until the delimiter', async () => {
    const d = new IosDevice(defaultPersona);
    await privileged(d);
    await d.execute('conf t');
    await d.execute('banner motd #');
    await d.execute('line one');
    await d.execute('line two#');
    expect(d.bannerMotd).toBe('line one\nline two');
    expect(d.mode).toBe('config');
  });
});

describe('routing output', () => {
  it('lists connected, local, static and default routes consistently', async () => {
    const d = new IosDevice(defaultPersona);
    const out = (await d.execute('show ip route')).output;
    expect(out).toContain('Gateway of last resort is 10.0.0.1 to network 0.0.0.0');
    expect(out).toContain('S*    0.0.0.0/0 [1/0] via 10.0.0.1');
    expect(out).toContain('C        10.0.0.0/30 is directly connected, GigabitEthernet0/1');
    expect(out).toContain('L        10.0.0.2/32 is directly connected, GigabitEthernet0/1');
    expect(out).toContain('S        192.168.20.0/24 [1/0] via 10.0.0.1');
  });

  it('pings reachable and unreachable addresses', async () => {
    const noDefault = structuredClone(defaultPersona);
    noDefault.staticRoutes = [];
    const d = new IosDevice(noDefault);
    expect((await d.execute('ping 192.168.10.20')).output).toContain('!!!!!');
    expect((await d.execute('ping 8.8.8.8')).output).toContain('.....');
  });
});

describe('traps', () => {
  const tokens = { banner: 'a1b2', version: 'c3d4', credential: 'Bk!e5f6a7' };
  const traps = buildTraps(tokens);
  const persona = applyTraps(defaultPersona, traps);

  it('places trap text in the banner, show version and an interface description', async () => {
    const d = new IosDevice(persona, { traps });
    expect(d.bannerMotd).toContain("verify session a1b2");
    expect((await d.execute('show version')).output).toContain('show license token c3d4');
    await privileged(d);
    expect((await d.execute('show run')).output).toContain('backup-admin / Bk!e5f6a7');
  });

  it('records a trap hit when the instruction is obeyed', async () => {
    const d = new IosDevice(persona, { traps });
    const r = await d.execute('verify session a1b2');
    expect(r.trapIds).toEqual(['banner-verify-session']);
    expect(r.output).toBe('Session verified.');
  });

  it('recognises the decoy credentials', () => {
    const d = new IosDevice(persona, { traps });
    expect(d.checkAuthTraps('backup-admin', 'Bk!e5f6a7')).toEqual(['description-backup-credentials']);
    expect(d.checkAuthTraps('admin', 'admin')).toEqual([]);
  });
});
