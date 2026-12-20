import { pool } from './db';

// Deletes all recorded sessions and events (for example between experiment runs).
// Requires --yes so it is never run by accident.
if (!process.argv.includes('--yes')) {
  console.log('This deletes all sessions and events. Run again with --yes to confirm.');
  process.exit(1);
}
await pool.query('TRUNCATE events, ground_truth, sessions, blocks, blocked_attempts');
console.log('all sessions, events and blocks deleted');
await pool.end();
