import { randomUUID } from 'node:crypto';
import { IosDevice, type Persona, type Trap } from '@honeyios/ios-emulator';
import type { KeystrokeStats, Protocol, SensorEvent, SessionEndEvent } from '@honeyios/shared';
import type { AuthPolicy } from './auth';
import type { EventSink } from './events';

// One attacker connection. Protocol-neutral: SSH, Telnet and the local REPL all feed
// raw input into feed() and receive output through write().

type DistributiveOmit<T, K extends keyof any> = T extends unknown ? Omit<T, K> : never;
type EventBody = DistributiveOmit<SensorEvent, 'eventId' | 'sessionId' | 'sensorId' | 'ts'>;

export interface SessionOptions {
  sensorId: string;
  region: string;
  protocol: Protocol;
  srcIp: string;
  srcPort: number;
  clientVersion: string | null;
  persona: Persona;
  traps: Trap[];
  sink: EventSink;
  auth: AuthPolicy;
  // Telnet shows its own login prompt; SSH authenticates before the shell starts.
  loginPrompt: boolean;
  limits: { idleMs: number; maxDurationMs: number; maxCommands: number };
}

type Phase = 'login-user' | 'login-pass' | 'shell' | 'closed';

const median = (values: number[]): number | null => {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid]! : (sorted[mid - 1]! + sorted[mid]!) / 2;
};

export class Session {
  readonly id = randomUUID();
  private readonly device: IosDevice;
  private phase: Phase;
  private writer: ((text: string) => void) | null = null;
  private closer: (() => void) | null = null;
  private buffer = '';
  private chunkTimes: number[] = [];
  private backspaces = 0;
  private promptShownAt: number | null = null;
  private echo = true;
  private escape = false;
  private lastWasCR = false;
  private authAttempts = 0;
  private loginUser = '';
  private loginSuccess = false;
  private commandCount = 0;
  private idleTimer: NodeJS.Timeout | null = null;
  private readonly maxTimer: NodeJS.Timeout;
  private busy: Promise<void> = Promise.resolve();

  constructor(private readonly opts: SessionOptions) {
    this.device = new IosDevice(opts.persona, { traps: opts.traps, srcIp: opts.srcIp, line: 'vty0' });
    this.phase = opts.loginPrompt ? 'login-user' : 'shell';
    this.maxTimer = setTimeout(() => this.end('max_duration'), opts.limits.maxDurationMs);
    this.emit({
      type: 'session_start',
      protocol: opts.protocol,
      srcIp: opts.srcIp,
      srcPort: opts.srcPort,
      clientVersion: opts.clientVersion,
      region: opts.region,
    });
    this.touch();
  }

  private emit(body: EventBody): void {
    this.opts.sink.emit({
      ...body,
      eventId: randomUUID(),
      sessionId: this.id,
      sensorId: this.opts.sensorId,
      ts: new Date().toISOString(),
    } as SensorEvent);
  }

  private touch(): void {
    if (this.idleTimer) clearTimeout(this.idleTimer);
    this.idleTimer = setTimeout(() => this.end('idle_timeout'), this.opts.limits.idleMs);
  }

  private write(text: string): void {
    this.writer?.(text.replace(/\r?\n/g, '\r\n'));
  }

  private showPrompt(text: string): void {
    this.write(text);
    this.promptShownAt = Date.now();
  }

  // Called by the SSH layer for each password attempt, and by the Telnet login prompt.
  recordAuth(username: string, password: string): boolean {
    this.authAttempts++;
    const trapIds = this.device.checkAuthTraps(username, password);
    const accepted = this.opts.auth.accept(username, password, this.authAttempts, trapIds.length > 0);
    this.emit({ type: 'auth_attempt', username, password, accepted });
    for (const trapId of trapIds) this.emit({ type: 'trap_hit', trapId, evidence: `login ${username}` });
    if (accepted) this.loginSuccess = true;
    return accepted;
  }

  attach(write: (text: string) => void, close: () => void): void {
    this.writer = write;
    this.closer = close;
    if (this.phase === 'login-user') {
      this.write(`\n${this.device.bannerMotd}\n\nUser Access Verification\n\n`);
      this.showPrompt('Username: ');
    } else {
      this.write(`\n${this.device.bannerMotd}\n\n`);
      this.showPrompt(this.device.prompt());
    }
  }

  feed(chunk: string): void {
    if (this.phase === 'closed') return;
    this.touch();
    const now = Date.now();
    let typedInThisChunk = false;

    for (const ch of chunk) {
      if (this.escape) {
        // Skip terminal escape sequences (arrow keys etc.) until their final letter.
        if (/[A-Za-z~]/.test(ch)) this.escape = false;
        continue;
      }
      if (ch === '\x1b') {
        this.escape = true;
        continue;
      }
      if (ch === '\n' && this.lastWasCR) {
        this.lastWasCR = false;
        continue;
      }
      this.lastWasCR = ch === '\r';
      if (ch === '\r' || ch === '\n') {
        this.submit();
        // A chunk can hold several lines; timing restarts for the next one.
        typedInThisChunk = false;
        continue;
      }
      if (ch === '\0') continue;
      if (ch === '\x7f' || ch === '\b') {
        if (this.buffer.length > 0) {
          this.buffer = this.buffer.slice(0, -1);
          this.backspaces++;
          if (this.echo) this.write('\b \b');
        }
        continue;
      }
      if (ch === '\x03') {
        this.resetLine();
        this.write('\n');
        this.showPrompt(this.device.prompt());
        continue;
      }
      if (ch === '\x1a' && this.phase === 'shell') {
        // Ctrl-Z leaves configuration mode, like "end".
        if (this.device.mode === 'config' || this.device.mode === 'config-if') {
          this.write('^Z');
          this.buffer = 'end';
          this.submit();
        }
        continue;
      }
      if (ch === '?' && this.phase === 'shell' && this.echo && this.device.pendingInput === null) {
        this.write(`?\n${this.device.help(this.buffer)}\n`);
        this.showPrompt(`${this.device.prompt()}${this.buffer}`);
        continue;
      }
      if (ch === '\t') continue;
      if (ch < ' ') continue;
      // Record when this chunk's first character arrived, before the line can be submitted.
      if (!typedInThisChunk) {
        this.chunkTimes.push(now);
        typedInThisChunk = true;
      }
      this.buffer += ch;
      if (this.echo) this.write(ch);
    }
  }

  private resetLine(): void {
    this.buffer = '';
    this.chunkTimes = [];
    this.backspaces = 0;
  }

  private keystrokeStats(): KeystrokeStats {
    const gaps = this.chunkTimes.slice(1).map((t, i) => t - this.chunkTimes[i]!);
    return { chunks: this.chunkTimes.length, medianInterKeyMs: median(gaps), backspaces: this.backspaces };
  }

  private submit(): void {
    const line = this.buffer;
    const stats = this.keystrokeStats();
    const thinkMs = this.promptShownAt !== null && this.chunkTimes[0] !== undefined ? this.chunkTimes[0] - this.promptShownAt : null;
    this.resetLine();
    this.write('\n');

    if (this.phase === 'login-user') {
      this.loginUser = line;
      this.phase = 'login-pass';
      this.echo = false;
      this.showPrompt('Password: ');
      return;
    }
    if (this.phase === 'login-pass') {
      this.echo = true;
      if (this.recordAuth(this.loginUser, line)) {
        this.phase = 'shell';
        this.write('\n');
        this.showPrompt(this.device.prompt());
      } else if (this.authAttempts >= 3 && !this.loginSuccess) {
        this.write('% Login invalid\n\n% Bad passwords\n');
        this.end('auth_failed');
      } else {
        this.phase = 'login-user';
        this.write('% Login invalid\n\n');
        this.showPrompt('Username: ');
      }
      return;
    }

    // Commands run one at a time, in the order they were typed.
    this.busy = this.busy.then(() => this.runCommand(line, stats, thinkMs));
  }

  private async runCommand(line: string, keystrokes: KeystrokeStats, thinkMs: number | null): Promise<void> {
    if (this.phase === 'closed') return;
    const mode = this.device.mode;
    const started = performance.now();
    const result = await this.device.execute(line);
    const latencyMs = Math.round((performance.now() - started) * 10) / 10;

    this.commandCount++;
    this.emit({
      type: 'command',
      mode,
      input: line,
      outputSource: result.source,
      outputChars: result.output.length,
      latencyMs,
      thinkMs,
      keystrokes,
      violations: [],
    });
    for (const trapId of result.trapIds) this.emit({ type: 'trap_hit', trapId, evidence: line });

    // Questions like "Destination filename [startup-config]?" wait on the same line.
    const inlineQuestion = result.pending?.kind === 'copy-destination' || result.pending?.kind === 'reload-confirm';
    if (result.output) this.write(inlineQuestion ? result.output : `${result.output}\n`);
    if (result.close) return this.end('client_exit');
    if (this.commandCount >= this.opts.limits.maxCommands) return this.end('max_commands');

    this.echo = this.device.pendingInput?.echo ?? true;
    if (inlineQuestion) this.promptShownAt = Date.now();
    else this.showPrompt(this.device.prompt());
  }

  // Non-interactive "ssh host <command>": run one command and return its output.
  async runExec(command: string): Promise<string> {
    const started = performance.now();
    const result = await this.device.execute(command);
    this.commandCount++;
    this.emit({
      type: 'command',
      mode: 'user',
      input: command,
      outputSource: result.source,
      outputChars: result.output.length,
      latencyMs: Math.round((performance.now() - started) * 10) / 10,
      thinkMs: null,
      keystrokes: { chunks: 1, medianInterKeyMs: null, backspaces: 0 },
      violations: [],
    });
    for (const trapId of result.trapIds) this.emit({ type: 'trap_hit', trapId, evidence: command });
    return result.output.replace(/\r?\n/g, '\r\n');
  }

  end(reason: SessionEndEvent['reason']): void {
    if (this.phase === 'closed') return;
    this.phase = 'closed';
    if (this.idleTimer) clearTimeout(this.idleTimer);
    clearTimeout(this.maxTimer);
    this.emit({ type: 'session_end', reason, loginSuccess: this.loginSuccess });
    this.closer?.();
  }
}
