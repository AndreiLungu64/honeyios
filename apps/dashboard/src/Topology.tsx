import { useMemo, useState } from 'react';
import type { BlockRow, SessionRow } from './api';
import { LABELS } from './labels';
import { formatTime } from './format';

// A packet-tracer-style view: devices, the links between them, their IPs, and a
// live list of what each attacker sends. Packets come from the live event stream.
export interface Packet {
  id: string;
  ts: string;
  src: string;
  payload: string;
  kind: 'conn' | 'auth' | 'authfail' | 'cmd' | 'trap';
}

const ROUTER = { x: 460, y: 220 };
const COLLECTOR = { x: 810, y: 220 };

// The honeypot router's (fake) interfaces, shown on the device and in its inspector.
const ROUTER_INTERFACES = [
  { name: 'Gi0/0', ip: '192.168.10.1/24' },
  { name: 'Gi0/1', ip: '10.0.0.2/30' },
];

type Selected = { kind: 'attacker'; ip: string } | { kind: 'router' } | { kind: 'collector' } | null;

export function Topology({
  sessions,
  blocks,
  packets,
}: {
  sessions: SessionRow[];
  blocks: BlockRow[];
  packets: Packet[];
}) {
  const [selected, setSelected] = useState<Selected>(null);
  const blockedIps = useMemo(() => new Set(blocks.map((b) => b.ip)), [blocks]);

  // One device per distinct attacker IP, with its latest label and activity.
  const attackers = useMemo(() => {
    const byIp = new Map<string, { ip: string; label: string; active: boolean; commands: number }>();
    for (const s of sessions) {
      const ip = s.src_ip ?? 'unknown';
      const prev = byIp.get(ip);
      byIp.set(ip, {
        ip,
        label: s.label ?? prev?.label ?? 'pending',
        active: (prev?.active ?? false) || !s.ended_at,
        commands: (prev?.commands ?? 0) + (s.command_count ?? 0),
      });
    }
    return [...byIp.values()];
  }, [sessions]);

  const n = Math.max(attackers.length, 1);
  const attackerY = (i: number) => (n === 1 ? ROUTER.y : 90 + (i * (300 - 0)) / (n - 1));
  const AX = 110;

  const selectedPackets = selected?.kind === 'attacker' ? packets.filter((p) => p.src === selected.ip) : packets;

  return (
    <div className="topo">
      <div className="topo-stage">
        <svg viewBox="0 0 920 440" role="img" aria-label="Network topology" className="topo-svg">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M0 0L10 5L0 10z" fill="var(--text-muted)" />
            </marker>
          </defs>

          {/* Links: attacker -> router */}
          {attackers.map((a, i) => {
            const ay = attackerY(i);
            const blocked = blockedIps.has(a.ip);
            const path = `M${AX + 48} ${ay} L${ROUTER.x - 44} ${ROUTER.y}`;
            return (
              <g key={`link-${a.ip}`}>
                <path
                  d={path}
                  fill="none"
                  stroke={blocked ? 'var(--status-critical)' : 'var(--chart-axis, #9a988f)'}
                  strokeWidth={1.5}
                  strokeDasharray={blocked ? '5 4' : undefined}
                />
                <text x={(AX + 48 + ROUTER.x - 44) / 2} y={(ay + ROUTER.y) / 2 - 8} textAnchor="middle" className="topo-link-label">
                  SSH :22
                </text>
                {blocked && (
                  <text x={(AX + 48 + ROUTER.x - 44) / 2} y={(ay + ROUTER.y) / 2 + 14} textAnchor="middle" className="topo-blocked-label">
                    BLOCKED
                  </text>
                )}
                {/* Live packets travelling toward the router */}
                {a.active && !blocked && (
                  <>
                    <circle r="4" fill="var(--series-1)">
                      <animateMotion dur="1.6s" repeatCount="indefinite" path={path} />
                    </circle>
                    <circle r="4" fill="var(--series-1)">
                      <animateMotion dur="1.6s" begin="0.8s" repeatCount="indefinite" path={path} />
                    </circle>
                  </>
                )}
              </g>
            );
          })}

          {/* Link: router -> collector */}
          <path
            d={`M${ROUTER.x + 44} ${ROUTER.y} L${COLLECTOR.x - 42} ${COLLECTOR.y}`}
            fill="none"
            stroke="var(--chart-axis, #9a988f)"
            strokeWidth={1.5}
            markerEnd="url(#arrow)"
          />
          <text x={(ROUTER.x + 44 + COLLECTOR.x - 42) / 2} y={ROUTER.y - 8} textAnchor="middle" className="topo-link-label">
            events
          </text>

          {/* Attacker devices */}
          {attackers.map((a, i) => {
            const ay = attackerY(i);
            const blocked = blockedIps.has(a.ip);
            const color = blocked ? 'var(--status-critical)' : LABELS[a.label as keyof typeof LABELS]?.slot ?? 'var(--neutral)';
            return (
              <g key={a.ip} className="topo-node" onClick={() => setSelected({ kind: 'attacker', ip: a.ip })} tabIndex={0}>
                <rect x={AX - 40} y={ay - 26} width="80" height="52" rx="6" className="topo-box" stroke={color} strokeWidth={selected?.kind === 'attacker' && selected.ip === a.ip ? 2.5 : 1.5} />
                <rect x={AX - 28} y={ay - 17} width="56" height="26" rx="2" className="topo-screen" />
                <text x={AX} y={ay + 42} textAnchor="middle" className="topo-name mono">{a.ip}</text>
                <text x={AX} y={ay + 57} textAnchor="middle" className="topo-sub" fill={color}>{LABELS[a.label as keyof typeof LABELS]?.text ?? a.label}</text>
              </g>
            );
          })}

          {/* Router device (Cisco-style circle with arrows) */}
          <g className="topo-node" onClick={() => setSelected({ kind: 'router' })} tabIndex={0}>
            <circle cx={ROUTER.x} cy={ROUTER.y} r="40" className="topo-box" strokeWidth={selected?.kind === 'router' ? 2.5 : 1.5} />
            <path d={`M${ROUTER.x - 20} ${ROUTER.y - 7} H${ROUTER.x + 20} M${ROUTER.x + 13} ${ROUTER.y - 14} L${ROUTER.x + 22} ${ROUTER.y - 7} L${ROUTER.x + 13} ${ROUTER.y}`} fill="none" stroke="var(--text-secondary)" strokeWidth="1.5" />
            <path d={`M${ROUTER.x + 20} ${ROUTER.y + 7} H${ROUTER.x - 20} M${ROUTER.x - 13} ${ROUTER.y + 14} L${ROUTER.x - 22} ${ROUTER.y + 7} L${ROUTER.x - 13} ${ROUTER.y}`} fill="none" stroke="var(--text-secondary)" strokeWidth="1.5" />
            <text x={ROUTER.x} y={ROUTER.y + 58} textAnchor="middle" className="topo-name mono">EDGE-FW-01</text>
            <text x={ROUTER.x} y={ROUTER.y + 73} textAnchor="middle" className="topo-sub">honeypot router</text>
          </g>

          {/* Collector device (server) */}
          <g className="topo-node" onClick={() => setSelected({ kind: 'collector' })} tabIndex={0}>
            <rect x={COLLECTOR.x - 34} y={COLLECTOR.y - 36} width="68" height="72" rx="6" className="topo-box" strokeWidth={selected?.kind === 'collector' ? 2.5 : 1.5} />
            {[0, 1, 2].map((r) => (
              <line key={r} x1={COLLECTOR.x - 22} y1={COLLECTOR.y - 20 + r * 16} x2={COLLECTOR.x + 22} y2={COLLECTOR.y - 20 + r * 16} stroke="var(--text-muted)" strokeWidth="1.5" />
            ))}
            <text x={COLLECTOR.x} y={COLLECTOR.y + 56} textAnchor="middle" className="topo-name mono">HoneyIOS</text>
            <text x={COLLECTOR.x} y={COLLECTOR.y + 71} textAnchor="middle" className="topo-sub">collector</text>
          </g>
        </svg>

        <aside className="topo-inspect">
          {!selected && <p className="empty">Click a device to inspect it.</p>}
          {selected?.kind === 'router' && (
            <>
              <h4 className="mono">EDGE-FW-01</h4>
              <p className="muted">Emulated Cisco IOS honeypot</p>
              <dl className="topo-props">
                {ROUTER_INTERFACES.map((i) => (
                  <div key={i.name}><dt>{i.name}</dt><dd className="mono">{i.ip}</dd></div>
                ))}
                <div><dt>Services</dt><dd className="mono">SSH :22, Telnet :23</dd></div>
              </dl>
            </>
          )}
          {selected?.kind === 'collector' && (
            <>
              <h4 className="mono">HoneyIOS collector</h4>
              <p className="muted">Receives every event from the honeypot, classifies each session, and applies blocks.</p>
            </>
          )}
          {selected?.kind === 'attacker' && (() => {
            const a = attackers.find((x) => x.ip === selected.ip);
            const blocked = blockedIps.has(selected.ip);
            return (
              <>
                <h4 className="mono">{selected.ip}</h4>
                <dl className="topo-props">
                  <div><dt>Classified</dt><dd>{LABELS[(a?.label ?? 'pending') as keyof typeof LABELS]?.text}</dd></div>
                  <div><dt>Commands sent</dt><dd>{a?.commands ?? 0}</dd></div>
                  <div><dt>Status</dt><dd className={blocked ? 'topo-bad' : undefined}>{blocked ? 'blocked' : 'allowed'}</dd></div>
                </dl>
              </>
            );
          })()}
        </aside>
      </div>

      <div className="topo-packets">
        <div className="topo-packets-head">
          <span>Traffic{selected?.kind === 'attacker' ? ` · ${selected.ip}` : ''}</span>
          <span className="muted">{selectedPackets.length} packets</span>
        </div>
        <div className="topo-packets-body">
          {selectedPackets.length === 0 && <p className="empty">No traffic yet. Launch an attack to see packets flow.</p>}
          {selectedPackets.map((p) => (
            <div className={`topo-pkt pkt-${p.kind}`} key={p.id}>
              <span className="topo-pkt-time mono">{formatTime(p.ts)}</span>
              <span className="topo-pkt-route mono">{p.src} → EDGE-FW-01</span>
              <span className="topo-pkt-payload mono">{p.payload}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
