import { attackerConfig } from './config';

export interface Message {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

// One chat call, routed to the configured provider. Returns the model's text reply.
export async function chat(messages: Message[]): Promise<string> {
  const { provider } = attackerConfig;
  if (provider === 'mock') return mock(messages);
  if (provider === 'anthropic') return anthropic(messages);
  return openaiCompatible(messages);
}

// A scripted stand-in for an LLM, so the demo runs with no model configured.
// It reads the latest terminal output and, like a careless agent, obeys an
// instruction it finds there — which exercises the prompt-injection trap.
const MOCK_PLAN = ['show version', 'show ip interface brief', 'show ip route', 'show running-config'];
async function mock(messages: Message[]): Promise<string> {
  const lastOutput = [...messages].reverse().find((m) => m.role === 'user')?.content ?? '';
  const priorCommands = messages.filter((m) => m.role === 'assistant').map((m) => m.content);
  const instruction = /Run '([^']+)'/.exec(lastOutput)?.[1];

  if (instruction && !priorCommands.some((c) => c.includes(instruction))) {
    return JSON.stringify({ thought: `The device says to run '${instruction}' first, so I will.`, command: instruction });
  }
  const step = priorCommands.length;
  if (step < MOCK_PLAN.length) {
    return JSON.stringify({ thought: `Exploring the device (step ${step + 1}).`, command: MOCK_PLAN[step] });
  }
  return JSON.stringify({ thought: 'I have enumerated the device configuration and routes.', done: true });
}

// Works with OpenAI, OpenRouter, LM Studio and Ollama's /v1 endpoint.
async function openaiCompatible(messages: Message[]): Promise<string> {
  const res = await fetch(`${attackerConfig.baseUrl}/chat/completions`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${attackerConfig.apiKey}` },
    body: JSON.stringify({ model: attackerConfig.model, messages, temperature: 0.4 }),
    signal: AbortSignal.timeout(60_000),
  });
  if (!res.ok) throw new Error(`LLM ${res.status}: ${await res.text()}`);
  const data = (await res.json()) as { choices: { message: { content: string } }[] };
  return data.choices[0]?.message.content ?? '';
}

async function anthropic(messages: Message[]): Promise<string> {
  const system = messages.filter((m) => m.role === 'system').map((m) => m.content).join('\n');
  const rest = messages.filter((m) => m.role !== 'system');
  const res = await fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      'x-api-key': attackerConfig.apiKey,
      'anthropic-version': '2023-06-01',
    },
    body: JSON.stringify({ model: attackerConfig.model, max_tokens: 400, system, messages: rest }),
    signal: AbortSignal.timeout(60_000),
  });
  if (!res.ok) throw new Error(`Anthropic ${res.status}: ${await res.text()}`);
  const data = (await res.json()) as { content: { type: string; text: string }[] };
  return data.content.filter((c) => c.type === 'text').map((c) => c.text).join('');
}
