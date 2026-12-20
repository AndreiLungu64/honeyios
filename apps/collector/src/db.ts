import pg from 'pg';
import { collectorConfig } from './config';

if (!collectorConfig.databaseUrl) {
  throw new Error('DATABASE_URL is not set (see .env.example)');
}

export const pool = new pg.Pool({ connectionString: collectorConfig.databaseUrl, max: 10 });
