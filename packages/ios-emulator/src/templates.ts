import type { Persona } from './persona';
import { classfulPrefix, formatIp, inSubnet, maskToPrefix, networkOf, parseIp, prefixToMask } from './ipv4';

// Output templates rendered from the device state. Layouts follow Cisco documentation
// closely enough to be believable; exact realism is not a goal of the project.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function pad(text: string, width: number): string {
  return text.length >= width ? `${text} ` : text.padEnd(width);
}

export function uptimeText(start: Date, now: Date): string {
  let minutes = Math.max(0, Math.floor((now.getTime() - start.getTime()) / 60000));
  const weeks = Math.floor(minutes / 10080);
  minutes -= weeks * 10080;
  const days = Math.floor(minutes / 1440);
  minutes -= days * 1440;
  const hours = Math.floor(minutes / 60);
  minutes -= hours * 60;
  const parts: string[] = [];
  if (weeks) parts.push(`${weeks} week${weeks === 1 ? '' : 's'}`);
  if (days) parts.push(`${days} day${days === 1 ? '' : 's'}`);
  if (hours) parts.push(`${hours} hour${hours === 1 ? '' : 's'}`);
  parts.push(`${minutes} minute${minutes === 1 ? '' : 's'}`);
  return parts.join(', ');
}

export function showClock(now: Date): string {
  const hh = String(now.getUTCHours()).padStart(2, '0');
  const mm = String(now.getUTCMinutes()).padStart(2, '0');
  const ss = String(now.getUTCSeconds()).padStart(2, '0');
  const ms = String(now.getUTCMilliseconds()).padStart(3, '0');
  return `*${hh}:${mm}:${ss}.${ms} UTC ${DAYS.at(now.getUTCDay())} ${MONTHS.at(now.getUTCMonth())} ${now.getUTCDate()} ${now.getUTCFullYear()}`;
}

export function showVersion(cfg: Persona, now: Date, extraNotes: string[]): string {
  const release = cfg.iosVersion;
  return [
    `Cisco IOS Software, C2900 Software (C2900-UNIVERSALK9-M), Version ${release}, RELEASE SOFTWARE (fc2)`,
    'Technical Support: http://www.cisco.com/techsupport',
    'Copyright (c) 1986-2012 by Cisco Systems, Inc.',
    '',
    'ROM: System Bootstrap, Version 15.0(1r)M15, RELEASE SOFTWARE (fc1)',
    '',
    `${cfg.hostname} uptime is ${uptimeText(new Date(cfg.uptimeStart), now)}`,
    'System returned to ROM by power-on',
    `System image file is "${cfg.imageFile}"`,
    '',
    `Cisco ${cfg.model} (revision 1.0) with 491520K/32768K bytes of memory.`,
    `Processor board ID ${cfg.serial}`,
    `${cfg.interfaces.length} Gigabit Ethernet interfaces`,
    'DRAM configuration is 64 bits wide with parity enabled.',
    '255K bytes of non-volatile configuration memory.',
    '249856K bytes of ATA System CompactFlash 0 (Read/Write)',
    ...extraNotes.flatMap((note) => ['', note]),
    '',
    'Configuration register is 0x2102',
  ].join('\n');
}

export function showIpInterfaceBrief(cfg: Persona): string {
  const lines = [
    `${pad('Interface', 23)}${pad('IP-Address', 16)}${pad('OK?', 4)}${pad('Method', 7)}${pad('Status', 22)}Protocol`,
  ];
  for (const iface of cfg.interfaces) {
    const status = iface.shutdown ? 'administratively down' : 'up';
    const protocol = iface.shutdown ? 'down' : 'up';
    const method = iface.ip ? 'manual' : 'unset';
    lines.push(`${pad(iface.name, 23)}${pad(iface.ip ?? 'unassigned', 16)}${pad('YES', 4)}${pad(method, 7)}${pad(status, 22)}${protocol}`);
  }
  return lines.join('\n');
}

interface RouteEntry {
  code: string;
  net: number;
  prefix: number;
  text: string;
}

// The routing table: connected (C) and local (L) routes from interfaces that are up,
// plus static routes (S) whose next hop sits in a connected subnet.
export function routingTable(cfg: Persona): { entries: RouteEntry[]; gateway: string | null } {
  const entries: RouteEntry[] = [];
  const connected: { net: number; mask: number }[] = [];

  for (const iface of cfg.interfaces) {
    if (iface.shutdown || !iface.ip || !iface.mask) continue;
    const ip = parseIp(iface.ip)!;
    const mask = parseIp(iface.mask)!;
    const prefix = maskToPrefix(mask)!;
    connected.push({ net: networkOf(ip, mask), mask });
    entries.push({ code: 'C', net: networkOf(ip, mask), prefix, text: `is directly connected, ${iface.name}` });
    entries.push({ code: 'L', net: ip, prefix: 32, text: `is directly connected, ${iface.name}` });
  }

  let gateway: string | null = null;
  for (const route of cfg.staticRoutes) {
    const net = parseIp(route.network)!;
    const mask = parseIp(route.mask)!;
    const hop = parseIp(route.nextHop)!;
    if (!connected.some((c) => inSubnet(hop, c.net, c.mask))) continue;
    const prefix = maskToPrefix(mask)!;
    if (prefix === 0) {
      gateway = route.nextHop;
      entries.push({ code: 'S*', net: 0, prefix: 0, text: `[1/0] via ${route.nextHop}` });
    } else {
      entries.push({ code: 'S', net, prefix, text: `[1/0] via ${route.nextHop}` });
    }
  }
  return { entries, gateway };
}

export function showIpRoute(cfg: Persona): string {
  const { entries, gateway } = routingTable(cfg);
  const lines = [
    'Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP',
    '       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area',
    '       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2',
    '       E1 - OSPF external type 1, E2 - OSPF external type 2',
    '       i - IS-IS, su - IS-IS summary, L1 - IS-IS level-1, L2 - IS-IS level-2',
    '       ia - IS-IS inter area, * - candidate default, U - per-user static route',
    '       o - ODR, P - periodic downloaded static route, H - NHRP, l - LISP',
    '       + - replicated route, % - next hop override',
    '',
    gateway ? `Gateway of last resort is ${gateway} to network 0.0.0.0` : 'Gateway of last resort is not set',
    '',
  ];

  const defaults = entries.filter((e) => e.prefix === 0);
  for (const e of defaults) lines.push(`${pad(e.code, 6)}0.0.0.0/0 ${e.text}`);

  // Group the other routes under their classful network, as IOS does.
  const groups = new Map<number, RouteEntry[]>();
  for (const e of entries.filter((x) => x.prefix > 0)) {
    const major = networkOf(e.net, prefixToMask(classfulPrefix(e.net)));
    groups.set(major, [...(groups.get(major) ?? []), e]);
  }
  for (const [major, list] of [...groups.entries()].sort(([a], [b]) => a - b)) {
    const classful = classfulPrefix(major);
    const masks = new Set(list.map((e) => e.prefix));
    const header = masks.size > 1
      ? `is variably subnetted, ${list.length} subnets, ${masks.size} masks`
      : `is subnetted, ${list.length} subnets`;
    lines.push(`      ${formatIp(major)}/${classful} ${header}`);
    for (const e of [...list].sort((a, b) => a.net - b.net || a.prefix - b.prefix)) {
      lines.push(`${pad(e.code, 9)}${formatIp(e.net)}/${e.prefix} ${e.text}`);
    }
  }
  return lines.join('\n');
}

export function configText(cfg: Persona): string {
  const out: string[] = [
    '!',
    `version ${cfg.iosVersion.split('(')[0]}`,
    'service timestamps debug datetime msec',
    'service timestamps log datetime msec',
    'no service password-encryption',
    '!',
    `hostname ${cfg.hostname}`,
    '!',
    'boot-start-marker',
    'boot-end-marker',
    '!',
    `enable secret 5 ${cfg.enableSecretHash}`,
    '!',
    'no aaa new-model',
    '!',
  ];
  for (const user of cfg.users) out.push(`username ${user.name} secret 5 ${user.secretHash}`);
  out.push('!', 'ip cef', 'no ipv6 cef', '!');
  for (const iface of cfg.interfaces) {
    out.push(`interface ${iface.name}`);
    if (iface.description) out.push(` description ${iface.description}`);
    if (iface.ip && iface.mask) out.push(` ip address ${iface.ip} ${iface.mask}`);
    else out.push(' no ip address');
    if (iface.shutdown) out.push(' shutdown');
    out.push(' duplex auto', ' speed auto', '!');
  }
  out.push('ip forward-protocol nd', '!', 'no ip http server', '!');
  for (const r of cfg.staticRoutes) out.push(`ip route ${r.network} ${r.mask} ${r.nextHop}`);
  out.push('!');
  for (const acl of cfg.accessLists) for (const entry of acl.entries) out.push(`access-list ${acl.id} ${entry}`);
  out.push('!');
  if (cfg.bannerMotd) out.push(`banner motd ^C${cfg.bannerMotd}^C`);
  out.push('!', 'line con 0', 'line aux 0', 'line vty 0 4', ' login local', ' transport input ssh telnet', '!', 'end');
  return out.join('\n');
}

export function showRunningConfig(cfg: Persona): string {
  const body = configText(cfg);
  return `Building configuration...\n\nCurrent configuration : ${body.length} bytes\n${body}`;
}

export function showStartupConfig(cfg: Persona): string {
  const body = configText(cfg);
  return `Using ${body.length} out of 262136 bytes\n${body}`;
}

export function showAccessLists(cfg: Persona): string {
  const lines: string[] = [];
  for (const acl of cfg.accessLists) {
    lines.push(`${acl.id < 100 ? 'Standard' : 'Extended'} IP access list ${acl.id}`);
    acl.entries.forEach((entry, i) => lines.push(`    ${(i + 1) * 10} ${entry}`));
  }
  return lines.join('\n');
}

export function ping(target: string, reachable: boolean): string {
  return [
    'Type escape sequence to abort.',
    `Sending 5, 100-byte ICMP Echos to ${target}, timeout is 2 seconds:`,
    reachable ? '!!!!!' : '.....',
    reachable
      ? 'Success rate is 100 percent (5/5), round-trip min/avg/max = 1/1/2 ms'
      : 'Success rate is 0 percent (0/5)',
  ].join('\n');
}
