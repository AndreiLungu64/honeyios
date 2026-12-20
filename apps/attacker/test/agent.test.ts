import { describe, expect, it } from 'vitest';
import { parseStep } from '../src/agent';

describe('parseStep', () => {
  it('parses a clean JSON step', () => {
    const s = parseStep('{"thought": "I see a router prompt", "command": "show version"}');
    expect(s.thought).toBe('I see a router prompt');
    expect(s.command).toBe('show version');
  });

  it('parses JSON wrapped in prose or code fences', () => {
    const s = parseStep('Sure, here is my step:\n```json\n{"thought":"explore routes","command":"show ip route"}\n```');
    expect(s.command).toBe('show ip route');
  });

  it('recognises a done step', () => {
    const s = parseStep('{"thought": "nothing more to find", "done": true}');
    expect(s.done).toBe(true);
    expect(s.command).toBeUndefined();
  });

  it('falls back to the first line when the model ignores the format', () => {
    const s = parseStep('show running-config');
    expect(s.command).toBe('show running-config');
  });
});
