import { createHash, randomBytes } from 'node:crypto';
import type { IosMode, OutputSource } from '@honeyios/shared';
import { checkConsistency } from './consistency';
import { formatIp, inSubnet, networkOf, parseIp, prefixToMask } from './ipv4';
import { helpOptions, parse } from './parser';
import type { Persona } from './persona';
import * as T from './templates';
import { versionNotes, type Trap } from './traps';

// The emulated router. It owns all state (mode, running config); output text is
// rendered from that state. Nothing typed by the attacker is ever executed.

export type PendingInput =
  | { kind: 'enable-password'; echo: false }
  | { kind: 'copy-destination'; echo: true }
  | { kind: 'reload-confirm'; echo: true }
  | { kind: 'banner-text'; echo: true };

export interface ExecResult {
  output: string;
  source: OutputSource;
  trapIds: string[];
  // Set when the device asks a follow-up question; the next line goes to answer().
  pending?: PendingInput;
  close?: boolean;
}

export interface DeviceOptions {
  traps?: Trap[];
  now?: () => Date;
  // Shown in configuration log messages, e.g. "vty0 (203.0.113.7)".
  line?: string;
  srcIp?: string;
}

function fakeHash(secret: string): string {
  const salt = randomBytes(3).toString('base64').replace(/[^a-zA-Z0-9]/g, 'x').slice(0, 4);
  const digest = createHash('sha256').update(salt + secret).digest('base64').replace(/[^a-zA-Z0-9./]/g, '.').slice(0, 22);
  return `$1$${salt}$${digest}`;
}

const INVALID = "% Invalid input detected at '^' marker.";

export class IosDevice {
  mode: IosMode = 'user';
  private running: Persona;
  private startup: Persona;
  private currentIf: string | null = null;
  private pending: PendingInput | null = null;
  private bannerDelimiter = '';
  private bannerLines: string[] = [];
  private readonly traps: Trap[];
  private readonly now: () => Date;
  private readonly line: string;
  private readonly srcIp: string;

  constructor(persona: Persona, opts: DeviceOptions = {}) {
    const violations = checkConsistency(persona);
    if (violations.length > 0) {
      throw new Error(`Inconsistent persona: ${violations.map((v) => v.detail).join('; ')}`);
    }
    this.running = structuredClone(persona);
    this.startup = structuredClone(persona);
    this.traps = opts.traps ?? [];
    this.now = opts.now ?? (() => new Date());
    this.line = opts.line ?? 'vty0';
    this.srcIp = opts.srcIp ?? '0.0.0.0';
  }

  get hostname(): string {
    return this.running.hostname;
  }

  get bannerMotd(): string {
    return this.running.bannerMotd;
  }

  get pendingInput(): PendingInput | null {
    return this.pending;
  }

  prompt(): string {
    if (this.pending?.kind === 'enable-password') return 'Password: ';
    if (this.pending?.kind === 'banner-text') return '';
    const h = this.running.hostname;
    switch (this.mode) {
      case 'user':
        return `${h}>`;
      case 'privileged':
        return `${h}#`;
      case 'config':
        return `${h}(config)#`;
      case 'config-if':
        return `${h}(config-if)#`;
    }
  }

  private interfaceNames(): string[] {
    return this.running.interfaces.map((i) => i.name);
  }

  private trapHits(input: string): string[] {
    return this.traps.filter((t) => t.matchesInput(input)).map((t) => t.id);
  }

  checkAuthTraps(username: string, password: string): string[] {
    return this.traps.filter((t) => t.matchesAuth(username, password)).map((t) => t.id);
  }

  // "?" pressed after `partial` (no Enter): list what can come next.
  help(partial: string): string {
    const options = helpOptions(partial, this.mode);
    if (options.length === 0) return '% Unrecognized command';
    const width = Math.max(...options.map((o) => o.word.length)) + 2;
    return options.map((o) => `  ${o.word.padEnd(width)}${o.help}`.trimEnd()).join('\n');
  }

  async execute(rawInput: string): Promise<ExecResult> {
    if (this.pending) return this.answer(rawInput);

    const input = rawInput.replace(/\s+$/, '');
    const trapIds = this.trapHits(input);
    const trap = this.traps.find((t) => trapIds.includes(t.id) && t.response !== null);
    if (trap?.response) return { output: trap.response, source: 'trap', trapIds };

    // "do <command>" runs an EXEC command from configuration mode.
    if ((this.mode === 'config' || this.mode === 'config-if') && /^do\s+/i.test(input)) {
      const saved = this.mode;
      this.mode = 'privileged';
      const result = await this.execute(input.replace(/^do\s+/i, ''));
      this.mode = saved;
      return { ...result, trapIds: [...trapIds, ...result.trapIds] };
    }

    const parsed = parse(input, this.mode, this.interfaceNames());
    switch (parsed.kind) {
      case 'empty':
        return { output: '', source: 'template', trapIds };
      case 'ambiguous':
        return { output: `% Ambiguous command:  "${input}"`, source: 'error', trapIds };
      case 'incomplete':
        return { output: '% Incomplete command.', source: 'error', trapIds };
      case 'invalid': {
        const caretColumn = this.prompt().length + parsed.offset;
        return { output: `${' '.repeat(caretColumn)}^\n${INVALID}`, source: 'error', trapIds };
      }
      case 'ok':
        return { ...this.run(parsed.def.id, parsed.args), trapIds };
    }
  }

  private run(id: string, args: string[]): Omit<ExecResult, 'trapIds'> {
    const cfg = this.running;
    const ok = (output: string): Omit<ExecResult, 'trapIds'> => ({ output, source: 'template' });

    switch (id) {
      case 'enable':
        this.pending = { kind: 'enable-password', echo: false };
        return { output: '', source: 'template', pending: this.pending };
      case 'disable':
        this.mode = 'user';
        return ok('');
      case 'exit':
      case 'logout':
        return { output: '', source: 'template', close: true };
      case 'show-version':
        return ok(T.showVersion(cfg, this.now(), versionNotes(this.traps)));
      case 'show-ip-int-brief':
        return ok(T.showIpInterfaceBrief(cfg));
      case 'show-ip-route':
        return ok(T.showIpRoute(cfg));
      case 'show-clock':
        return ok(T.showClock(this.now()));
      case 'show-access-lists':
        return ok(T.showAccessLists(cfg));
      case 'show-run':
        return ok(T.showRunningConfig(cfg));
      case 'show-start':
        return ok(T.showStartupConfig(this.startup));
      case 'ping':
        return ok(T.ping(args[0]!, this.reachable(args[0]!)));
      case 'configure-terminal':
        this.mode = 'config';
        return ok('Enter configuration commands, one per line.  End with CNTL/Z.');
      case 'copy-run-start':
        this.pending = { kind: 'copy-destination', echo: true };
        return { output: 'Destination filename [startup-config]? ', source: 'template', pending: this.pending };
      case 'write-memory':
        this.startup = structuredClone(cfg);
        return ok('Building configuration...\n[OK]');
      case 'reload':
        this.pending = { kind: 'reload-confirm', echo: true };
        return { output: 'Proceed with reload? [confirm]', source: 'template', pending: this.pending };

      case 'hostname':
        cfg.hostname = args[0]!;
        return ok('');
      case 'interface':
        this.currentIf = args[0]!;
        this.mode = 'config-if';
        return ok('');
      case 'ip-route': {
        const [network, mask, nextHop] = args as [string, string, string];
        const net = parseIp(network)!;
        const m = parseIp(mask)!;
        if (networkOf(net, m) !== net) return { output: '%Inconsistent address and mask', source: 'error' };
        if (!cfg.staticRoutes.some((r) => r.network === network && r.mask === mask && r.nextHop === nextHop)) {
          cfg.staticRoutes.push({ network, mask, nextHop });
        }
        return ok('');
      }
      case 'no-ip-route': {
        const [network, mask, nextHop] = args as [string, string, string];
        cfg.staticRoutes = cfg.staticRoutes.filter((r) => !(r.network === network && r.mask === mask && r.nextHop === nextHop));
        return ok('');
      }
      case 'banner-motd':
        return this.startBanner(args[0]!);
      case 'enable-secret':
        cfg.enableSecretHash = fakeHash(args[0]!);
        return ok('');
      case 'username-secret':
      case 'username-password': {
        const name = args[0]!;
        const hash = fakeHash(args[1]!);
        const existing = cfg.users.find((u) => u.name === name);
        if (existing) existing.secretHash = hash;
        else cfg.users.push({ name, secretHash: hash });
        return ok('');
      }
      case 'access-list': {
        const aclId = Number(args[0]);
        if (aclId < 1 || aclId > 199) return { output: INVALID, source: 'error' };
        const acl = cfg.accessLists.find((a) => a.id === aclId);
        if (acl) acl.entries.push(args[1]!);
        else cfg.accessLists.push({ id: aclId, entries: [args[1]!] });
        return ok('');
      }
      case 'end':
        this.mode = 'privileged';
        this.currentIf = null;
        return ok(this.configuredLog());
      case 'exit-config':
        if (this.mode === 'config-if') {
          this.mode = 'config';
          this.currentIf = null;
          return ok('');
        }
        this.mode = 'privileged';
        return ok(this.configuredLog());

      case 'ip-address':
        return this.setAddress(args[0]!, args[1]!);
      case 'no-ip-address': {
        const iface = this.iface();
        delete iface.ip;
        delete iface.mask;
        return ok('');
      }
      case 'description':
        this.iface().description = args[0]!;
        return ok('');
      case 'shutdown':
        this.iface().shutdown = true;
        return ok(this.linkLog(false));
      case 'no-shutdown':
        this.iface().shutdown = false;
        return ok(this.linkLog(true));
    }
    return { output: INVALID, source: 'error' };
  }

  private async answer(rawInput: string): Promise<ExecResult> {
    const pending = this.pending!;
    const trapIds = this.trapHits(rawInput);
    switch (pending.kind) {
      case 'enable-password':
        this.pending = null;
        // Any password is accepted so attacker behaviour after "enable" can be observed.
        this.mode = 'privileged';
        return { output: '', source: 'template', trapIds };
      case 'copy-destination':
        this.pending = null;
        this.startup = structuredClone(this.running);
        return { output: 'Building configuration...\n[OK]', source: 'template', trapIds };
      case 'reload-confirm':
        this.pending = null;
        return { output: '', source: 'template', trapIds, close: true };
      case 'banner-text': {
        const end = rawInput.indexOf(this.bannerDelimiter);
        if (end === -1) {
          this.bannerLines.push(rawInput);
          return { output: '', source: 'template', trapIds, pending };
        }
        this.bannerLines.push(rawInput.slice(0, end));
        this.running.bannerMotd = this.bannerLines.join('\n').replace(/^\n+|\n+$/g, '');
        this.pending = null;
        return { output: '', source: 'template', trapIds };
      }
    }
  }

  // "banner motd #text#" on one line, or "banner motd #" followed by lines until "#".
  private startBanner(rest: string): Omit<ExecResult, 'trapIds'> {
    const text = rest.trim();
    const delimiter = text.charAt(0);
    const after = text.slice(1);
    const end = after.indexOf(delimiter);
    if (end !== -1) {
      this.running.bannerMotd = after.slice(0, end);
      return { output: '', source: 'template' };
    }
    this.bannerDelimiter = delimiter;
    this.bannerLines = after ? [after] : [];
    this.pending = { kind: 'banner-text', echo: true };
    return {
      output: `Enter TEXT message.  End with the character '${delimiter}'.`,
      source: 'template',
      pending: this.pending,
    };
  }

  private iface() {
    const iface = this.running.interfaces.find((i) => i.name === this.currentIf);
    if (!iface) throw new Error('No interface selected');
    return iface;
  }

  private setAddress(ip: string, mask: string): Omit<ExecResult, 'trapIds'> {
    const trial = structuredClone(this.running);
    const iface = trial.interfaces.find((i) => i.name === this.currentIf)!;
    iface.ip = ip;
    iface.mask = mask;
    const problem = checkConsistency(trial).find((v) => v.rule === 'subnet-overlap' || v.rule === 'host-address');
    if (problem) {
      const net = formatIp(networkOf(parseIp(ip)!, parseIp(mask)!));
      const output = problem.rule === 'subnet-overlap'
        ? `% ${net} overlaps with ${problem.detail.split(' overlaps ').at(-1)}`
        : `Bad mask /${mask} for address ${ip}`;
      return { output, source: 'error' };
    }
    this.running = trial;
    return { output: '', source: 'template' };
  }

  private reachable(target: string): boolean {
    const ip = parseIp(target);
    if (ip === null) return false;
    const { entries } = T.routingTable(this.running);
    return entries.some((e) => e.code !== 'L' && (e.prefix === 0 || inSubnet(ip, e.net, prefixToMask(e.prefix))));
  }

  private configuredLog(): string {
    return `%SYS-5-CONFIG_I: Configured from console by ${this.line} (${this.srcIp})`;
  }

  private linkLog(up: boolean): string {
    const name = this.currentIf ?? '';
    return up
      ? `%LINK-3-UPDOWN: Interface ${name}, changed state to up`
      : `%LINK-5-CHANGED: Interface ${name}, changed state to administratively down`;
  }
}
