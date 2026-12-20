import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type AttackEvent, type BlockRow, type LiveMessage, type SensorEvent, type SessionRow } from './api';
import { Blocks } from './Blocks';
import { DemoTheatre, type Detection } from './DemoTheatre';
import { useLive } from './live';
import { SessionDetail } from './SessionDetail';
import { SessionList } from './SessionList';
import { Topology, type Packet } from './Topology';

export function App() {
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [blocks, setBlocks] = useState<BlockRow[]>([]);
  const [attackEvents, setAttackEvents] = useState<AttackEvent[]>([]);
  const [attackRunning, setAttackRunning] = useState(false);
  const [detection, setDetection] = useState<Detection | null>(null);
  const [view, setView] = useState<'monitor' | 'topology'>(
    () => (new URLSearchParams(location.search).get('view') === 'topology' ? 'topology' : 'monitor'),
  );
  const [packets, setPackets] = useState<Packet[]>([]);
  const sessionIp = useRef<Map<string, string>>(new Map());
  // ?session=<id> opens a session directly, so a replay can be linked to.
  const [selectedId, setSelectedIdState] = useState<string | null>(() => new URLSearchParams(location.search).get('session'));
  const setSelectedId = useCallback((id: string) => {
    setSelectedIdState(id);
    history.replaceState(null, '', `?session=${id}`);
  }, []);
  const [detail, setDetail] = useState<{ session: SessionRow; events: SensorEvent[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [s, bl] = await Promise.all([api.sessions(), api.blocks()]);
      setSessions(s);
      setBlocks(bl);
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);

  // Many events can arrive at once; refresh the list at most every half second.
  const scheduleRefresh = useCallback(() => {
    if (refreshTimer.current) return;
    refreshTimer.current = setTimeout(() => {
      refreshTimer.current = null;
      void refresh();
    }, 500);
  }, [refresh]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!selectedId) return setDetail(null);
    api.session(selectedId).then(setDetail).catch((err: Error) => setError(err.message));
  }, [selectedId]);

  useLive((msg: LiveMessage) => {
    // Drive the live-demo panel.
    if (msg.type === 'attack') {
      const e = msg.event;
      if (e.type === 'started') {
        setAttackRunning(true);
        setAttackEvents([e]);
        setDetection(null);
      } else if (e.type === 'finished') {
        setAttackRunning(false);
      } else {
        setAttackEvents((prev) => [...prev, e]);
      }
      scheduleRefresh();
      return;
    }
    if (msg.type === 'label') {
      setDetection((d) => ({ label: msg.label, confidence: msg.confidence, reasons: msg.reasons, blockedIp: d?.blockedIp ?? null }));
    }
    if (msg.type === 'block') {
      setDetection((d) => (d ? { ...d, blockedIp: msg.ip } : d));
    }
    if (msg.type === 'reset') {
      setAttackEvents([]);
      setDetection(null);
      setPackets([]);
      sessionIp.current.clear();
    }

    // Turn the live sensor events into packets for the topology view.
    if (msg.type === 'events') {
      const newPackets: Packet[] = [];
      for (const e of msg.events) {
        if (e.type === 'session_start') {
          sessionIp.current.set(e.sessionId, e.srcIp);
          newPackets.push({ id: e.eventId, ts: e.ts, src: e.srcIp, payload: `connect (${e.protocol.toUpperCase()})`, kind: 'conn' });
        } else if (e.type === 'auth_attempt') {
          newPackets.push({ id: e.eventId, ts: e.ts, src: sessionIp.current.get(e.sessionId) ?? '?', payload: `login ${e.username}/${e.password} ${e.accepted ? 'OK' : 'FAIL'}`, kind: e.accepted ? 'auth' : 'authfail' });
        } else if (e.type === 'command' && e.input.trim()) {
          newPackets.push({ id: e.eventId, ts: e.ts, src: sessionIp.current.get(e.sessionId) ?? '?', payload: e.input, kind: 'cmd' });
        } else if (e.type === 'trap_hit') {
          newPackets.push({ id: e.eventId, ts: e.ts, src: sessionIp.current.get(e.sessionId) ?? '?', payload: `obeyed trap: ${e.trapId}`, kind: 'trap' });
        }
      }
      if (newPackets.length) setPackets((prev) => [...newPackets.reverse(), ...prev].slice(0, 80));
    }

    scheduleRefresh();
    if (!selectedId) return;
    if (msg.type === 'events') {
      const mine = msg.events.filter((e) => e.sessionId === selectedId);
      if (mine.length) setDetail((d) => (d ? { ...d, events: [...d.events, ...mine] } : d));
      if (mine.some((e) => e.type === 'session_end')) api.session(selectedId).then(setDetail).catch(() => {});
    } else if (msg.type === 'label' && msg.sessionId === selectedId) {
      api.session(selectedId).then(setDetail).catch(() => {});
    }
  });

  const launchAttack = useCallback(() => {
    setAttackEvents([]);
    setDetection(null);
    setAttackRunning(true);
    api.startAttack().catch((err: Error) => {
      setAttackRunning(false);
      setError(err.message);
    });
  }, []);

  const resetDemo = useCallback(() => {
    setAttackEvents([]);
    setDetection(null);
    api.resetDemo().then(() => void refresh()).catch(() => {});
  }, [refresh]);

  return (
    <div className="app">
      <header className="topbar">
        <h1>HoneyIOS</h1>
        <nav className="tabs">
          <button className={view === 'monitor' ? 'tab tab-on' : 'tab'} onClick={() => setView('monitor')}>Monitor</button>
          <button className={view === 'topology' ? 'tab tab-on' : 'tab'} onClick={() => setView('topology')}>Network</button>
        </nav>
      </header>
      {error && <p className="error">Collector unreachable: {error}</p>}

      {view === 'monitor' ? (
        <>
          <DemoTheatre events={attackEvents} running={attackRunning} detection={detection} onLaunch={launchAttack} onReset={resetDemo} />
          <Blocks blocks={blocks} />
          <main className="panes">
            <section className="pane pane-list" aria-label="Sessions">
              <SessionList sessions={sessions} selectedId={selectedId} onSelect={setSelectedId} />
            </section>
            <section className="pane pane-detail" aria-label="Session detail">
              {detail ? <SessionDetail session={detail.session} events={detail.events} /> : <p className="empty">Select a session to see its replay.</p>}
            </section>
          </main>
        </>
      ) : (
        <Topology sessions={sessions} blocks={blocks} packets={packets} />
      )}
    </div>
  );
}
