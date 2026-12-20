import type { SessionLabel } from './api';

// Label identity: three categorical colours (validated for colour-blind separation)
// plus neutral grey for the low-interest labels. The text is always shown, so
// colour never carries the meaning alone.
export const LABELS: Record<SessionLabel | 'pending', { text: string; slot: string }> = {
  ai_agent: { text: 'AI agent', slot: 'var(--series-1)' },
  script: { text: 'Script', slot: 'var(--series-2)' },
  human: { text: 'Human', slot: 'var(--series-3)' },
  scanner: { text: 'Scanner', slot: 'var(--neutral)' },
  unknown: { text: 'Unknown', slot: 'var(--neutral)' },
  pending: { text: 'In progress', slot: 'var(--neutral)' },
};

export const LABEL_ORDER: (SessionLabel | 'pending')[] = ['ai_agent', 'script', 'human', 'scanner', 'unknown', 'pending'];

export function LabelBadge({ label, confidence }: { label: SessionLabel | null; confidence?: number | null }) {
  const info = LABELS[label ?? 'pending'];
  return (
    <span className="badge">
      <span className="badge-dot" style={{ background: info.slot }} aria-hidden="true" />
      {info.text}
      {confidence != null && <span className="badge-conf">{Math.round(confidence * 100)}%</span>}
    </span>
  );
}
