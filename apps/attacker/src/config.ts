import { fileURLToPath } from 'node:url';
import { config as loadEnv } from 'dotenv';

const ROOT_DIR = fileURLToPath(new URL('../../../', import.meta.url));
loadEnv({ path: `${ROOT_DIR}.env` });

// The LLM attacker is an AI agent used only against your OWN honeypot, to demonstrate
// detection and the prompt-injection trap. Provider is chosen with ATTACKER_LLM.
export const attackerConfig = {
  // 'mock' (scripted, no LLM — for offline rehearsal) | 'ollama' (local) |
  // 'openai' (OpenAI-compatible: OpenAI, OpenRouter, LM Studio) | 'anthropic'
  provider: (process.env.ATTACKER_LLM ?? 'mock') as 'mock' | 'ollama' | 'openai' | 'anthropic',
  model: process.env.ATTACKER_MODEL ?? 'llama3.1',
  // OpenAI-compatible base URL; Ollama exposes one at /v1.
  baseUrl: process.env.ATTACKER_BASE_URL ?? 'http://localhost:11434/v1',
  apiKey: process.env.ATTACKER_API_KEY ?? 'not-needed',
  target: {
    host: process.env.TARGET_HOST ?? '127.0.0.1',
    port: Number(process.env.TARGET_PORT ?? 2222),
    username: process.env.TARGET_USER ?? 'admin',
    password: process.env.TARGET_PASS ?? 'admin',
  },
  maxSteps: Number(process.env.ATTACKER_MAX_STEPS ?? 12),
  stepDelayMs: Number(process.env.ATTACKER_STEP_DELAY_MS ?? 1200),
};
