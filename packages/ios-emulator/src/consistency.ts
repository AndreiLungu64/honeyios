import type { Persona } from './persona';
import { inSubnet, isUsableHost, maskToPrefix, networkOf, parseIp, subnetsOverlap } from './ipv4';

// Checks that the fake router's configuration is something a real router could have.
// A networking-literate attacker or examiner would notice any of these mistakes.

export interface Violation {
  rule: string;
  detail: string;
}

export function checkConsistency(config: Persona): Violation[] {
  const violations: Violation[] = [];
  const connected: { name: string; net: number; mask: number; up: boolean }[] = [];

  for (const iface of config.interfaces) {
    if (iface.ip === undefined && iface.mask === undefined) continue;
    const ip = parseIp(iface.ip ?? '');
    const mask = parseIp(iface.mask ?? '');
    if (ip === null || mask === null) {
      violations.push({ rule: 'address-format', detail: `${iface.name}: invalid address or mask` });
      continue;
    }
    if (maskToPrefix(mask) === null) {
      violations.push({ rule: 'mask-contiguous', detail: `${iface.name}: mask ${iface.mask} is not contiguous` });
      continue;
    }
    if (!isUsableHost(ip, mask)) {
      violations.push({ rule: 'host-address', detail: `${iface.name}: ${iface.ip} is a network or broadcast address` });
    }
    for (const other of connected) {
      if (subnetsOverlap(ip, mask, other.net, other.mask)) {
        violations.push({ rule: 'subnet-overlap', detail: `${iface.name} overlaps ${other.name}` });
      }
    }
    connected.push({ name: iface.name, net: networkOf(ip, mask), mask, up: !iface.shutdown });
  }

  for (const route of config.staticRoutes) {
    const net = parseIp(route.network);
    const mask = parseIp(route.mask);
    const nextHop = parseIp(route.nextHop);
    if (net === null || mask === null || nextHop === null || maskToPrefix(mask) === null) {
      violations.push({ rule: 'route-format', detail: `ip route ${route.network} ${route.mask} ${route.nextHop}` });
      continue;
    }
    if (networkOf(net, mask) !== net) {
      violations.push({ rule: 'route-network', detail: `${route.network} is not a network address for ${route.mask}` });
    }
    // The router can only reach a next hop that sits in one of its own connected subnets.
    if (!connected.some((c) => inSubnet(nextHop, c.net, c.mask))) {
      violations.push({ rule: 'next-hop-unreachable', detail: `next hop ${route.nextHop} is not in a connected subnet` });
    }
  }

  return violations;
}
