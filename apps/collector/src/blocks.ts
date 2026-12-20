import type pg from 'pg';

// IPs here are never blocked (the student's own admin machine). Loopback is NOT
// listed by default, so a local demo can block the simulated attacker and show it working.
const ALLOWLIST = new Set((process.env.BLOCK_ALLOWLIST ?? '').split(',').map((s) => s.trim()).filter(Boolean));

const BLOCK_MINUTES = Number(process.env.BLOCK_MINUTES ?? 10);

export interface ActiveBlock {
  ip: string;
  reason: string | null;
  session_id: string | null;
  created_at: string;
  expires_at: string;
}

// Adds a block for the session's source IP. Returns the block, or null if the IP
// is on the allowlist or already blocked.
export async function blockSession(client: pg.PoolClient, sessionId: string, reason: string): Promise<ActiveBlock | null> {
  const { rows } = await client.query<{ src_ip: string | null }>('SELECT src_ip FROM sessions WHERE id = $1', [sessionId]);
  const ip = rows[0]?.src_ip;
  if (!ip || ALLOWLIST.has(ip)) return null;

  const already = await client.query('SELECT 1 FROM active_blocks WHERE ip = $1', [ip]);
  if (already.rowCount && already.rowCount > 0) return null;

  const inserted = await client.query<ActiveBlock>(
    `INSERT INTO blocks (ip, reason, session_id, expires_at)
     VALUES ($1, $2, $3, now() + ($4 || ' minutes')::interval)
     RETURNING ip, reason, session_id, created_at, expires_at`,
    [ip, reason, sessionId, String(BLOCK_MINUTES)],
  );
  return inserted.rows[0] ?? null;
}

export async function activeBlocks(client: pg.Pool | pg.PoolClient): Promise<ActiveBlock[]> {
  const { rows } = await client.query<ActiveBlock>('SELECT ip, reason, session_id, created_at, expires_at FROM active_blocks ORDER BY expires_at DESC');
  return rows;
}
