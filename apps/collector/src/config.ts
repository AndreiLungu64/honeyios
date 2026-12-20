import { fileURLToPath } from 'node:url';
import { config as loadEnv } from 'dotenv';

export const ROOT_DIR = fileURLToPath(new URL('../../../', import.meta.url));
loadEnv({ path: `${ROOT_DIR}.env` });

export const collectorConfig = {
  port: Number(process.env.COLLECTOR_PORT ?? 4000),
  ingestToken: process.env.INGEST_TOKEN ?? '',
  databaseUrl: process.env.DATABASE_URL ?? '',
};
