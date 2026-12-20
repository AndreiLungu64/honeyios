import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { config as loadEnv } from 'dotenv';

export const ROOT_DIR = fileURLToPath(new URL('../../../', import.meta.url));
loadEnv({ path: `${ROOT_DIR}.env` });

export const DATA_DIR = `${ROOT_DIR}data/`;
mkdirSync(DATA_DIR, { recursive: true });

function num(name: string, fallback: number): number {
  const value = process.env[name];
  return value ? Number(value) : fallback;
}

export const sensorConfig = {
  sensorId: process.env.SENSOR_ID ?? 'local-dev',
  region: process.env.SENSOR_REGION ?? 'local',
  sshPort: num('SSH_PORT', 2222),
  telnetPort: num('TELNET_PORT', 2323),
  collectorUrl: process.env.COLLECTOR_URL || null,
  collectorToken: process.env.COLLECTOR_TOKEN ?? '',
  // A login succeeds on this attempt number even with unknown credentials, so attackers get in.
  acceptAfterAttempts: num('ACCEPT_AFTER_ATTEMPTS', 3),
  limits: {
    idleMs: num('IDLE_TIMEOUT_MS', 5 * 60_000),
    maxDurationMs: num('MAX_SESSION_MS', 30 * 60_000),
    maxCommands: num('MAX_COMMANDS', 500),
  },
};
