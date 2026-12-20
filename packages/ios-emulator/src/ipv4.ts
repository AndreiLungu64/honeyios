// IPv4 helpers (CCNA concept 3: addresses and subnet masks).
// Addresses are handled as unsigned 32-bit integers.

export function parseIp(text: string): number | null {
  const parts = text.trim().split('.');
  if (parts.length !== 4) return null;
  let value = 0;
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return null;
    const octet = Number(part);
    if (octet > 255) return null;
    value = value * 256 + octet;
  }
  return value >>> 0;
}

export function formatIp(value: number): string {
  return [24, 16, 8, 0].map((shift) => (value >>> shift) & 255).join('.');
}

// A valid mask is a run of 1-bits followed by 0-bits, e.g. 255.255.255.0 = /24.
export function maskToPrefix(mask: number): number | null {
  const inverted = ~mask >>> 0;
  if ((inverted & (inverted + 1)) !== 0) return null;
  let prefix = 0;
  for (let bit = 31; bit >= 0; bit--) {
    if ((mask >>> bit) & 1) prefix++;
    else break;
  }
  return prefix;
}

export function prefixToMask(prefix: number): number {
  return prefix === 0 ? 0 : (0xffffffff << (32 - prefix)) >>> 0;
}

export function networkOf(ip: number, mask: number): number {
  return (ip & mask) >>> 0;
}

export function broadcastOf(ip: number, mask: number): number {
  return (networkOf(ip, mask) | (~mask >>> 0)) >>> 0;
}

// True when ip is a usable host address inside the subnet (not the network or broadcast address).
// /31 and /32 have no separate network/broadcast addresses.
export function isUsableHost(ip: number, mask: number): boolean {
  const prefix = maskToPrefix(mask);
  if (prefix === null) return false;
  if (prefix >= 31) return true;
  return ip !== networkOf(ip, mask) && ip !== broadcastOf(ip, mask);
}

export function inSubnet(ip: number, network: number, mask: number): boolean {
  return networkOf(ip, mask) === networkOf(network, mask);
}

export function subnetsOverlap(netA: number, maskA: number, netB: number, maskB: number): boolean {
  const shorter = maskToPrefix(maskA)! <= maskToPrefix(maskB)! ? maskA : maskB;
  return networkOf(netA, shorter) === networkOf(netB, shorter);
}

// Classful network of an address (used by `show ip route` to group subnets).
export function classfulPrefix(ip: number): number {
  const first = ip >>> 24;
  if (first < 128) return 8;
  if (first < 192) return 16;
  return 24;
}
