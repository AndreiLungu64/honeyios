import type { ReactNode } from 'react';
import type { SensorEvent, SessionRow } from './api';
import { formatDateTime, formatDuration, formatPercent } from './format';
import { LABELS } from './labels';

const MODE_PROMPT: Record<string, string> = { user: '>', privileged: '#', config: '(config)#', 'config-if': '(config-if)#' };

type LogKind = 'conn' | 'auth' | 'authfail' | 'cmd' | 'trap' | 'end';

interface LogRow {
  kind: LogKind;
  tag: string;
  message: ReactNode;
}

function toRow(event: SensorEvent): LogRow {
  switch (event.type) {
    case 'session_start':
      return {
        kind: 'conn',
        tag: 'conn',
        message: <>open {event.protocol} <span className="lv-dim">{event.srcIp}:{event.srcPort}</span></>,
      };
    case 'auth_attempt':
      return {
        kind: event.accepted ? 'auth' : 'authfail',
        tag: 'auth',
        message: (
          <>
            {event.username}:{event.password} <span className="lv-dim">{event.accepted ? 'accepted' : 'rejected'}</span>
          </>
        ),
      };
    case 'command':
      return {
        kind: 'cmd',
        tag: 'cmd',
        message: (
          <>
            <span className="lv-prompt">{MODE_PROMPT[event.mode]}</span> {event.input || <span className="lv-dim">(empty)</span>}
            <span className="lv-meta">
              {event.keystrokes.chunks > 1 ? `typed ${event.keystrokes.chunks} keys` : 'one line'}
              {event.keystrokes.backspaces > 0 && ` · ${event.keystrokes.backspaces} bksp`}
              {event.thinkMs != null && ` · ${formatDuration(event.thinkMs)}`}
              {` · ${event.outputSource}`}
            </span>
          </>
        ),
      };
    case 'trap_hit':
      return {
        kind: 'trap',
        tag: 'trap',
        message: <>trap {event.trapId} triggered <span className="lv-dim">“{event.evidence}”</span></>,
      };
    case 'session_end':
      return { kind: 'end', tag: 'end', message: <>close <span className="lv-dim">{event.reason.replace(/_/g, ' ')}</span></> };
  }
}

function Fields({ session }: { session: SessionRow }) {
  const f = session.features ?? {};
  const trapHits = Array.isArray(f.trapHits) ? (f.trapHits as string[]) : [];
  const rows: [string, ReactNode][] = [
    ['lines_one_piece', formatPercent(f.burstRatio)],
    ['median_think', formatDuration(f.medianThinkMs as number | null)],
    ['near_repeats', formatPercent(f.nearRepeatRatio)],
    ['error_rate', formatPercent(f.errorRatio)],
    ['backspaces', String(f.backspaces ?? '—')],
    ['traps_obeyed', trapHits.length ? trapHits.join(', ') : '—'],
  ];
  return (
    <div className="lv-fields">
      {rows.map(([k, v]) => (
        <div className={`lv-field${k === 'traps_obeyed' ? ' lv-field-wide' : ''}`} key={k}>
          <span className="lv-key">{k}</span>
          <span className="lv-val">{v}</span>
        </div>
      ))}
    </div>
  );
}

export function SessionDetail({ session, events }: { session: SessionRow; events: SensorEvent[] }) {
  const startMs = Date.parse(session.started_at ?? events[0]?.ts ?? new Date().toISOString());
  const label = session.label ?? 'pending';
  const confidence = session.label_confidence;

  return (
    <div className="logview">
      <div className="lv-head">
        <span className="lv-src mono">{session.src_ip ?? 'unknown'}</span>
        <span className="lv-head-meta mono">
          {session.protocol?.toUpperCase()} · {formatDateTime(session.started_at)} · {session.client_version ?? session.sensor_id}
        </span>
        <span className="lv-verdict">
          <span className="lv-dot" style={{ background: LABELS[label].slot }} aria-hidden="true" />
          {LABELS[label].text}
          {confidence != null && <span className="lv-conf">{Math.round(confidence * 100)}%</span>}
        </span>
      </div>

      {session.ended_at ? (
        <>
          {(session.label_reasons ?? []).length > 0 && (
            <div className="lv-reasons">{(session.label_reasons ?? []).map((r) => <span key={r}>{r}</span>)}</div>
          )}
          <Fields session={session} />
        </>
      ) : (
        <div className="lv-pending mono">running — classified on close</div>
      )}

      <div className="lv-log">
        {events.map((e) => {
          const row = toRow(e);
          return (
            <div className={`lv-row lv-${row.kind}`} key={e.eventId}>
              <span className="lv-time mono">+{formatDuration(Date.parse(e.ts) - startMs)}</span>
              <span className={`lv-tag lv-tag-${row.kind}`}>{row.tag}</span>
              <span className="lv-msg mono">{row.message}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
