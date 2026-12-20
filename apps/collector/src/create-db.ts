import pg from 'pg';
import { collectorConfig } from './config';

// Creates the database named in DATABASE_URL if it does not exist yet.
const url = new URL(collectorConfig.databaseUrl);
const name = url.pathname.slice(1);
if (!/^[a-z_][a-z0-9_]*$/i.test(name)) throw new Error(`Unexpected database name: ${name}`);

url.pathname = '/postgres';
const client = new pg.Client({ connectionString: url.toString() });
await client.connect();
const { rowCount } = await client.query('SELECT 1 FROM pg_database WHERE datname = $1', [name]);
if (rowCount === 0) {
  await client.query(`CREATE DATABASE ${name}`);
  console.log(`created database ${name}`);
} else {
  console.log(`database ${name} already exists`);
}
await client.end();
