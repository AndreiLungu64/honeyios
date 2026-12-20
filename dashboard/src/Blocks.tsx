import { useEffect, useState } from 'react';
import type { BlockRow } from './api';

// Counts down to a block's expiry, updating every second.
function Countdown({ expiresAt }: { expiresAt: string }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const left = Math.max(0, Math.round((Date.parse(expiresAt) - now) / 1000));
  return <span className="mono">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</span>;
}

export function Blocks({ blocks }: { blocks: BlockRow[] }) {
  if (blocks.length === 0) return null;
  return (
    <section className="blocks" aria-label="Blocked attackers">
      <h3>Blocked attackers</h3>
      <table className="block-table">
        <thead>
          <tr>
            <th>Source IP</th>
            <th>Reason</th>
            <th className="num">Refused since</th>
            <th className="num">Expires in</th>
          </tr>
        </thead>
        <tbody>
          {blocks.map((b) => (
            <tr key={b.ip}>
              <td className="mono">
                <span className="block-dot" aria-hidden="true" /> {b.ip}
              </td>
              <td>{b.reason ?? '—'}</td>
              <td className="num">{b.refused_attempts}</td>
              <td className="num"><Countdown expiresAt={b.expires_at} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
