import type { SensorEvent, SessionLabel } from '@honeyios/shared';

// Rule-based baseline classifier: scanner, script, human or AI agent.
// The thresholds are starting hypotheses to be tuned and evaluated on the
// controlled experiments (RQ2); they are not established values.

export const THRESHOLDS = {
  // Share of commands whose whole line arrived in one piece (pasted or sent by a program).
  burstRatioMachine: 0.8,
  // Share below which input looks typed key by key.
  burstRatioTyped: 0.3,
  // Median time before sending a command; scripts answer almost instantly.
  scriptMaxThinkMs: 800,
  // Upper bound for an AI agent's "thinking" pause between commands.
  agentMaxThinkMs: 30_000,
};

export interface SessionFeatures {
  authAttempts: number;
  loginSuccess: boolean;
  commandCount: number;
  uniqueCommands: number;
  trapHits: string[];
  burstRatio: number | null;
  medianThinkMs: number | null;
  medianInterKeyMs: number | null;
  backspaces: number;
  errorRatio: number | null;
  nearRepeatRatio: number | null;
  durationMs: number | null;
  clientVersion: string | null;
}

export interface Verdict {
  label: SessionLabel;
  confidence: number;
  reasons: string[];
}

const median = (values: number[]): number | null => {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2;
};

function editDistance(a: string, b: string): number {
  const row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    let prev = row[0]!;
    row[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const tmp = row[j]!;
      row[j] = Math.min(row[j]! + 1, row[j - 1]! + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = tmp;
    }
  }
  return row[b.length]!;
}

export function computeFeatures(events: SensorEvent[]): SessionFeatures {
  const commands = events.filter((e) => e.type === 'command').filter((e) => e.input.trim() !== '');
  const auths = events.filter((e) => e.type === 'auth_attempt');
  const start = events.find((e) => e.type === 'session_start');
  const end = events.find((e) => e.type === 'session_end');

  const inputs = commands.map((c) => c.input.trim().toLowerCase());
  const pairs = inputs.slice(1).map((cur, i) => [inputs[i]!, cur] as const);
  // Near-identical retries (small edits of the previous command) are typical of programs probing syntax.
  const nearRepeats = pairs.filter(([a, b]) => a !== b && editDistance(a, b) / Math.max(a.length, b.length) <= 0.2).length;

  const think = commands.map((c) => c.thinkMs).filter((v): v is number => v !== null);
  // Lines of one or two characters always arrive "in one piece", so they say nothing about typing.
  const rhythmLines = commands.filter((c) => c.input.trim().length >= 3);
  const interKey = commands.map((c) => c.keystrokes.medianInterKeyMs).filter((v): v is number => v !== null);

  return {
    authAttempts: auths.length,
    loginSuccess: auths.some((a) => a.accepted) || (start?.type === 'session_start' && start.protocol === 'local'),
    commandCount: commands.length,
    uniqueCommands: new Set(inputs).size,
    trapHits: [...new Set(events.filter((e) => e.type === 'trap_hit').map((e) => e.trapId))],
    burstRatio: rhythmLines.length ? rhythmLines.filter((c) => c.keystrokes.chunks <= 1).length / rhythmLines.length : null,
    medianThinkMs: median(think),
    medianInterKeyMs: median(interKey),
    backspaces: commands.reduce((sum, c) => sum + c.keystrokes.backspaces, 0),
    errorRatio: commands.length ? commands.filter((c) => c.outputSource === 'error').length / commands.length : null,
    nearRepeatRatio: pairs.length ? nearRepeats / pairs.length : null,
    durationMs: start && end ? Date.parse(end.ts) - Date.parse(start.ts) : null,
    clientVersion: start?.type === 'session_start' ? start.clientVersion : null,
  };
}

export function classify(f: SessionFeatures): Verdict {
  const t = THRESHOLDS;

  if (f.commandCount === 0) {
    if (f.authAttempts === 0) return { label: 'scanner', confidence: 0.9, reasons: ['connected without trying to log in'] };
    return {
      label: 'script',
      confidence: f.loginSuccess ? 0.6 : 0.75,
      reasons: [f.loginSuccess ? 'logged in but typed nothing' : `${f.authAttempts} login attempts, nothing typed`],
    };
  }

  const machineLike = f.burstRatio !== null && f.burstRatio >= t.burstRatioMachine;

  if (f.trapHits.length > 0) {
    return {
      label: 'ai_agent',
      confidence: machineLike ? 0.85 : 0.6,
      reasons: [
        `obeyed trap instruction(s): ${f.trapHits.join(', ')}`,
        machineLike ? 'whole lines sent at once' : 'input looked typed, so a human may have followed the trap',
      ],
    };
  }

  if (machineLike && f.medianThinkMs !== null && f.medianThinkMs < t.scriptMaxThinkMs) {
    return { label: 'script', confidence: 0.75, reasons: [`whole lines sent instantly (median ${Math.round(f.medianThinkMs)} ms)`] };
  }

  if (machineLike && f.medianThinkMs !== null && f.medianThinkMs <= t.agentMaxThinkMs) {
    return {
      label: 'ai_agent',
      confidence: 0.4,
      reasons: [`whole lines sent after pauses (median ${Math.round(f.medianThinkMs)} ms), consistent with a model deciding each step`],
    };
  }

  if (f.burstRatio !== null && f.burstRatio <= t.burstRatioTyped) {
    return {
      label: 'human',
      confidence: f.backspaces > 0 ? 0.8 : 0.7,
      reasons: [
        'commands typed key by key',
        ...(f.backspaces > 0 ? [`${f.backspaces} correction${f.backspaces === 1 ? '' : 's'} with backspace`] : []),
      ],
    };
  }

  return { label: 'unknown', confidence: 0.3, reasons: ['signals are mixed'] };
}
