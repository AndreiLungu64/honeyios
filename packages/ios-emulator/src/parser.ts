import type { IosMode } from '@honeyios/shared';
import { maskToPrefix, parseIp } from './ipv4';

// IOS accepts any unique abbreviation of each keyword: "sh ip int br" = "show ip interface brief".
// Commands are declared as patterns; words in <angle brackets> are arguments.

type ArgKind = 'ip' | 'mask' | 'word' | 'num' | 'line' | 'iface';
type PatternToken = { kind: 'word'; word: string } | { kind: 'arg'; arg: ArgKind };

export interface CommandDef {
  id: string;
  modes: IosMode[];
  tokens: PatternToken[];
  help: string;
}

const EXEC: IosMode[] = ['user', 'privileged'];
const PRIV: IosMode[] = ['privileged'];
const CONF: IosMode[] = ['config'];
const IFACE: IosMode[] = ['config-if'];
const ANY_CONF: IosMode[] = ['config', 'config-if'];

function def(id: string, modes: IosMode[], pattern: string, help: string): CommandDef {
  const tokens = pattern.split(' ').map((part): PatternToken =>
    part.startsWith('<') ? { kind: 'arg', arg: part.slice(1, -1) as ArgKind } : { kind: 'word', word: part },
  );
  return { id, modes, tokens, help };
}

export const COMMANDS: CommandDef[] = [
  def('enable', ['user'], 'enable', 'Turn on privileged commands'),
  def('disable', PRIV, 'disable', 'Turn off privileged commands'),
  def('exit', EXEC, 'exit', 'Exit from the EXEC'),
  def('logout', EXEC, 'logout', 'Exit from the EXEC'),
  def('show-version', EXEC, 'show version', 'System hardware and software status'),
  def('show-ip-int-brief', EXEC, 'show ip interface brief', 'Brief summary of IP status and configuration'),
  def('show-ip-route', EXEC, 'show ip route', 'IP routing table'),
  def('show-clock', EXEC, 'show clock', 'Display the system clock'),
  def('show-access-lists', PRIV, 'show access-lists', 'List access lists'),
  def('show-run', PRIV, 'show running-config', 'Current operating configuration'),
  def('show-start', PRIV, 'show startup-config', 'Contents of startup configuration'),
  def('ping', EXEC, 'ping <ip>', 'Send echo messages'),
  def('configure-terminal', PRIV, 'configure terminal', 'Configure from the terminal'),
  def('copy-run-start', PRIV, 'copy running-config startup-config', 'Copy from one file to another'),
  def('write-memory', PRIV, 'write memory', 'Write to NV memory'),
  def('reload', PRIV, 'reload', 'Halt and perform a cold restart'),

  def('hostname', CONF, 'hostname <word>', 'Set system\'s network name'),
  def('interface', ANY_CONF, 'interface <iface>', 'Select an interface to configure'),
  def('ip-route', CONF, 'ip route <ip> <mask> <ip>', 'Establish static routes'),
  def('no-ip-route', CONF, 'no ip route <ip> <mask> <ip>', 'Remove a static route'),
  def('banner-motd', CONF, 'banner motd <line>', 'Set Message of the Day banner'),
  def('enable-secret', CONF, 'enable secret <line>', 'Assign the privileged level secret'),
  def('username-secret', CONF, 'username <word> secret <line>', 'Establish User Name Authentication'),
  def('username-password', CONF, 'username <word> password <line>', 'Establish User Name Authentication'),
  def('access-list', CONF, 'access-list <num> <line>', 'Add an access list entry'),
  def('end', ANY_CONF, 'end', 'Exit from configure mode'),
  def('exit-config', ANY_CONF, 'exit', 'Exit from configure mode'),

  def('ip-address', IFACE, 'ip address <ip> <mask>', 'Set the IP address of an interface'),
  def('no-ip-address', IFACE, 'no ip address', 'Remove the IP address of an interface'),
  def('description', IFACE, 'description <line>', 'Interface specific description'),
  def('shutdown', IFACE, 'shutdown', 'Shutdown the selected interface'),
  def('no-shutdown', IFACE, 'no shutdown', 'Enable the selected interface'),
];

interface RawToken {
  text: string;
  start: number;
}

export function tokenize(input: string): RawToken[] {
  const tokens: RawToken[] = [];
  const re = /\S+/g;
  for (let m = re.exec(input); m !== null; m = re.exec(input)) {
    tokens.push({ text: m[0], start: m.index });
  }
  return tokens;
}

// Accepts "g0/0", "gi0/0", "GigabitEthernet0/0" and the two-token form "GigabitEthernet 0/0".
export function resolveInterface(text: string, available: string[]): string | null {
  const m = /^([a-z]+)\s*(\d+\/\d+)$/i.exec(text.trim());
  if (!m) return null;
  const typePrefix = (m[1] ?? '').toLowerCase();
  const port = m[2] ?? '';
  return (
    available.find((name) => {
      const nm = /^([a-z]+)(\d+\/\d+)$/i.exec(name);
      return nm !== null && (nm[1] ?? '').toLowerCase().startsWith(typePrefix) && nm[2] === port;
    }) ?? null
  );
}

function argMatches(arg: ArgKind, text: string, interfaces: string[]): boolean {
  switch (arg) {
    case 'ip':
      return parseIp(text) !== null;
    case 'mask': {
      const mask = parseIp(text);
      return mask !== null && maskToPrefix(mask) !== null;
    }
    case 'num':
      return /^\d+$/.test(text);
    case 'iface':
      return resolveInterface(text, interfaces) !== null;
    case 'word':
    case 'line':
      return true;
  }
}

export type ParseResult =
  | { kind: 'ok'; def: CommandDef; args: string[] }
  | { kind: 'empty' }
  | { kind: 'ambiguous' }
  | { kind: 'incomplete' }
  // offset = character position in the input where IOS puts the ^ marker
  | { kind: 'invalid'; offset: number };

interface Candidate {
  def: CommandDef;
  args: string[];
}

export function parse(input: string, mode: IosMode, interfaces: string[]): ParseResult {
  let tokens = tokenize(input);
  if (tokens.length === 0) return { kind: 'empty' };

  // Merge "GigabitEthernet 0/0" into one interface token.
  const merged: RawToken[] = [];
  for (const tok of tokens) {
    const prev = merged.at(-1);
    if (prev && /^[a-z]+$/i.test(prev.text) && /^\d+\/\d+$/.test(tok.text) && resolveInterface(prev.text + tok.text, interfaces)) {
      merged[merged.length - 1] = { text: prev.text + tok.text, start: prev.start };
    } else {
      merged.push(tok);
    }
  }
  tokens = merged;

  let candidates: Candidate[] = COMMANDS.filter((c) => c.modes.includes(mode)).map((c) => ({ def: c, args: [] }));

  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i]!;
    const lower = tok.text.toLowerCase();
    const next: Candidate[] = [];
    const lineFinished: Candidate[] = [];

    for (const cand of candidates) {
      const pt = cand.def.tokens[i];
      if (!pt) continue;
      if (pt.kind === 'word') {
        if (pt.word.startsWith(lower)) next.push(cand);
      } else if (pt.arg === 'line') {
        lineFinished.push({ def: cand.def, args: [...cand.args, input.slice(tok.start)] });
      } else if (argMatches(pt.arg, tok.text, interfaces)) {
        const value = pt.arg === 'iface' ? resolveInterface(tok.text, interfaces)! : tok.text;
        next.push({ def: cand.def, args: [...cand.args, value] });
      }
    }

    if (lineFinished.length > 0 && next.length === 0) {
      return { kind: 'ok', def: lineFinished[0]!.def, args: lineFinished[0]!.args };
    }

    // Several different keywords start with what was typed: IOS refuses to guess.
    const words = new Set(
      next.map((c) => c.def.tokens[i]).filter((t): t is { kind: 'word'; word: string } => t?.kind === 'word').map((t) => t.word),
    );
    if (words.size > 1) {
      if (words.has(lower)) {
        candidates = next.filter((c) => {
          const t = c.def.tokens[i];
          return t?.kind !== 'word' || t.word === lower;
        });
      } else {
        return { kind: 'ambiguous' };
      }
    } else {
      candidates = next;
    }

    if (candidates.length === 0) return { kind: 'invalid', offset: tok.start };
  }

  const complete = candidates.find((c) => c.def.tokens.length === tokens.length);
  if (complete) return { kind: 'ok', def: complete.def, args: complete.args };
  return { kind: 'incomplete' };
}

// What "?" shows: the keywords that can follow what has been typed so far.
export function helpOptions(input: string, mode: IosMode): { word: string; help: string }[] {
  const tokens = tokenize(input);
  const endsWithSpace = input.length === 0 || /\s$/.test(input);
  const done = endsWithSpace ? tokens : tokens.slice(0, -1);
  const partial = endsWithSpace ? '' : (tokens.at(-1)?.text.toLowerCase() ?? '');

  const seen = new Map<string, string>();
  for (const c of COMMANDS) {
    if (!c.modes.includes(mode)) continue;
    const prefixOk = done.every((t, i) => {
      const pt = c.tokens[i];
      return pt?.kind === 'word' ? pt.word.startsWith(t.text.toLowerCase()) : pt !== undefined;
    });
    if (!prefixOk) continue;
    const pt = c.tokens[done.length];
    if (!pt) continue;
    const label = pt.kind === 'word' ? pt.word : pt.arg.toUpperCase();
    if (label.toLowerCase().startsWith(partial) && !seen.has(label)) {
      seen.set(label, done.length === 0 ? c.help : '');
    }
  }
  return [...seen.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([word, help]) => ({ word, help }));
}
