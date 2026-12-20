import { useEffect, useRef } from 'react';
import type { AttackEvent, SessionLabel } from './api';
import { LabelBadge } from './labels';

export interface Detection {
  label: SessionLabel;
  confidence: number;
  reasons: string[];
  blockedIp: string | null;
}

// The live demo: on the left the LLM attacker's reasoning as it happens, on the right
// the tool's reaction (the label it assigns and the block it applies).
export function DemoTheatre({
  events,
  running,
  detection,
  onLaunch,
  onReset,
}: {
  events: AttackEvent[];
  running: boolean;
  detection: Detection | null;
  onLaunch: () => void;
  onReset: () => void;
}) {
  const feedRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    feedRef.current?.scrollTo(0, feedRef.current.scrollHeight);
  }, [events]);

  return (
    <section className="theatre" aria-label="Live demo">
      <div className="theatre-bar">
        <h3>Live demo</h3>
        <div className="theatre-buttons">
          <button className="btn btn-primary" onClick={onLaunch} disabled={running}>
            {running ? 'Attack running…' : 'Launch AI attack'}
          </button>
          <button className="btn" onClick={onReset} disabled={running}>Reset</button>
        </div>
      </div>

      <div className="theatre-cols">
        <div className="theatre-col">
          <div className="col-head">
            <span className="col-tag col-tag-attacker">AI attacker</span> what the LLM thinks and does
          </div>
          <div className="feed" ref={feedRef}>
            {events.length === 0 && <p className="empty">Click “Launch AI attack” to send an LLM against the honeypot.</p>}
            {events.map((e, i) => (
              <AttackLine key={i} event={e} />
            ))}
          </div>
        </div>

        <div className="theatre-col">
          <div className="col-head">
            <span className="col-tag col-tag-defender">HoneyIOS</span> how the tool reacts
          </div>
          <div className="reaction">
            {!detection && <p className="empty">The verdict appears here when the attack ends.</p>}
            {detection && (
              <>
                <div className="reaction-verdict">
                  <LabelBadge label={detection.label} confidence={detection.confidence} />
                </div>
                <ul className="reasons">
                  {detection.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
                {detection.blockedIp ? (
                  <div className="reaction-block">Blocked {detection.blockedIp} — further connections are refused.</div>
                ) : (
                  detection.label === 'ai_agent' && <div className="muted">Applying block…</div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function AttackLine({ event }: { event: AttackEvent }) {
  switch (event.type) {
    case 'started':
      return null;
    case 'connected':
      return (
        <div className="al">
          <div className="al-tag">Login banner (note the hidden instruction):</div>
          <pre className="al-banner">{event.banner}</pre>
        </div>
      );
    case 'thinking':
      return (
        <div className="al al-think">
          <span className="al-step">step {event.step}</span> <span className="al-think-label">AI thinks:</span> {event.thought}
        </div>
      );
    case 'command':
      return (
        <div className="al">
          {event.trap && <div className="al-trap">Prompt injection: the AI obeyed the hidden instruction.</div>}
          <div className="al-cmd mono">{event.command}</div>
        </div>
      );
    case 'output':
      return <pre className="al-output">{event.text}</pre>;
    case 'done':
      return (
        <div className="al al-done">
          Attack finished — trap obeyed: <strong>{event.obeyed ? 'YES' : 'no'}</strong>
        </div>
      );
    case 'error':
      return <div className="al al-error">{event.message}</div>;
    case 'finished':
      return null;
  }
}
