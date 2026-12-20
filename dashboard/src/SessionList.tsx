import type { SessionRow } from './api';
import { formatDateTime } from './format';
import { LabelBadge } from './labels';

export function SessionList({
  sessions,
  selectedId,
  onSelect,
}: {
  sessions: SessionRow[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  if (sessions.length === 0) {
    return <p className="empty">No sessions yet. Connect to the sensor over SSH or Telnet to create one.</p>;
  }
  return (
    <table className="sessions">
      <thead>
        <tr>
          <th>Started</th>
          <th>Source</th>
          <th>Protocol</th>
          <th className="num">Commands</th>
          <th>Label</th>
        </tr>
      </thead>
      <tbody>
        {sessions.map((s) => (
          <tr
            key={s.id}
            className={s.id === selectedId ? 'selected' : undefined}
            onClick={() => onSelect(s.id)}
            onKeyDown={(e) => e.key === 'Enter' && onSelect(s.id)}
            tabIndex={0}
            aria-selected={s.id === selectedId}
          >
            <td>{formatDateTime(s.started_at)}</td>
            <td className="mono">{s.src_ip ?? '—'}</td>
            <td>{s.protocol?.toUpperCase() ?? '—'}</td>
            <td className="num">{s.command_count ?? 0}</td>
            <td>{s.ended_at ? <LabelBadge label={s.label} /> : <span className="live-tag">live</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
