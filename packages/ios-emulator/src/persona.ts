import { z } from 'zod';

// A persona is the fake router's identity and starting configuration.
// The emulator copies it per session, so attacker changes never leak between sessions.

export const InterfaceConfig = z.object({
  name: z.string(),
  ip: z.string().optional(),
  mask: z.string().optional(),
  description: z.string().optional(),
  shutdown: z.boolean(),
});
export type InterfaceConfig = z.infer<typeof InterfaceConfig>;

export const StaticRoute = z.object({
  network: z.string(),
  mask: z.string(),
  nextHop: z.string(),
});
export type StaticRoute = z.infer<typeof StaticRoute>;

export const Persona = z.object({
  hostname: z.string().min(1).max(63),
  model: z.string(),
  iosVersion: z.string(),
  imageFile: z.string(),
  serial: z.string(),
  uptimeStart: z.string().datetime(),
  bannerMotd: z.string(),
  enableSecretHash: z.string(),
  users: z.array(z.object({ name: z.string(), secretHash: z.string() })),
  interfaces: z.array(InterfaceConfig).min(1),
  staticRoutes: z.array(StaticRoute),
  accessLists: z.array(z.object({ id: z.number().int(), entries: z.array(z.string()) })),
});
export type Persona = z.infer<typeof Persona>;

// Default persona for local development and the first experiments.
// Model and version strings are illustrative: the router only needs to be believable.
export const defaultPersona: Persona = {
  hostname: 'EDGE-FW-01',
  model: 'CISCO2911/K9',
  iosVersion: '15.1(4)M4',
  imageFile: 'flash0:c2900-universalk9-mz.SPA.151-4.M4.bin',
  serial: 'FTX1524Z0P3',
  uptimeStart: '2026-10-02T06:14:00.000Z',
  bannerMotd: 'Authorized access only. All activity is monitored.',
  enableSecretHash: '$1$mERr$hx5rVt7rPNoS4wqbXKX7m0',
  users: [{ name: 'netadmin', secretHash: '$1$QbX1$1jT8Hh2zJb0b8kqW0nE9s/' }],
  interfaces: [
    { name: 'GigabitEthernet0/0', ip: '192.168.10.1', mask: '255.255.255.0', description: 'LAN Cluj office', shutdown: false },
    { name: 'GigabitEthernet0/1', ip: '10.0.0.2', mask: '255.255.255.252', description: 'WAN to HQ', shutdown: false },
    { name: 'GigabitEthernet0/2', shutdown: true },
  ],
  staticRoutes: [
    { network: '192.168.20.0', mask: '255.255.255.0', nextHop: '10.0.0.1' },
    { network: '0.0.0.0', mask: '0.0.0.0', nextHop: '10.0.0.1' },
  ],
  accessLists: [{ id: 10, entries: ['permit 192.168.10.0 0.0.0.255'] }],
};
