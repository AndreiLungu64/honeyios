import { describe, expect, it } from 'vitest';
import { broadcastOf, formatIp, isUsableHost, maskToPrefix, networkOf, parseIp, subnetsOverlap } from '../src/ipv4';

const ip = (t: string) => parseIp(t)!;

describe('ipv4', () => {
  it('parses and formats addresses', () => {
    expect(formatIp(ip('192.168.10.1'))).toBe('192.168.10.1');
    expect(parseIp('256.1.1.1')).toBeNull();
    expect(parseIp('10.0.0')).toBeNull();
  });

  it('converts masks to prefix lengths and rejects non-contiguous masks', () => {
    expect(maskToPrefix(ip('255.255.255.0'))).toBe(24);
    expect(maskToPrefix(ip('255.255.255.252'))).toBe(30);
    expect(maskToPrefix(ip('0.0.0.0'))).toBe(0);
    expect(maskToPrefix(ip('255.0.255.0'))).toBeNull();
  });

  it('computes network and broadcast addresses', () => {
    expect(formatIp(networkOf(ip('10.0.0.2'), ip('255.255.255.252')))).toBe('10.0.0.0');
    expect(formatIp(broadcastOf(ip('10.0.0.2'), ip('255.255.255.252')))).toBe('10.0.0.3');
  });

  it('knows which addresses are usable hosts', () => {
    const m = ip('255.255.255.0');
    expect(isUsableHost(ip('192.168.10.1'), m)).toBe(true);
    expect(isUsableHost(ip('192.168.10.0'), m)).toBe(false);
    expect(isUsableHost(ip('192.168.10.255'), m)).toBe(false);
  });

  it('detects overlapping subnets', () => {
    expect(subnetsOverlap(ip('10.0.0.0'), ip('255.0.0.0'), ip('10.1.0.0'), ip('255.255.0.0'))).toBe(true);
    expect(subnetsOverlap(ip('10.0.0.0'), ip('255.255.255.252'), ip('10.0.0.4'), ip('255.255.255.252'))).toBe(false);
  });
});
