import { z } from "zod";
export const Protocol = z.enum(["ssh", "telnet", "local"]);
export type Protocol = z.infer<typeof Protocol>;

export const IosMode = z.enum(["user", "privileged", "config", "config-if"]);
export type IosMode = z.infer<typeof IosMode>;

export const OutputSource = z.enum(["template", "error", "trap"]);
export type OutputSource = z.infer<typeof OutputSource>;

const base = {
  eventId: z.string().uuid(),
  sessionId: z.string().uuid(),
  sensorId: z.string().min(1),
  ts: z.string().datetime(),
};

export const SessionStartEvent = z.object({
  ...base,
  type: z.literal("session_start"),
  protocol: Protocol,
  srcIp: z.string(),
  srcPort: z.number().int(),
  clientVersion: z.string().nullable(),
  region: z.string(),
});

export const AuthAttemptEvent = z.object({
  ...base,
  type: z.literal("auth_attempt"),
  username: z.string(),
  password: z.string(),
  accepted: z.boolean(),
});

export const KeystrokeStats = z.object({
  chunks: z.number().int(),
  medianInterKeyMs: z.number().nullable(),
  backspaces: z.number().int(),
});
export type KeystrokeStats = z.infer<typeof KeystrokeStats>;

export const CommandEvent = z.object({
  ...base,
  type: z.literal("command"),
  mode: IosMode,
  input: z.string(),
  outputSource: OutputSource,
  outputChars: z.number().int(),
  latencyMs: z.number(),
  thinkMs: z.number().nullable(),
  keystrokes: KeystrokeStats,
  violations: z.array(z.string()),
});

export const TrapHitEvent = z.object({
  ...base,
  type: z.literal("trap_hit"),
  trapId: z.string(),
  evidence: z.string(),
});

export const SessionEndEvent = z.object({
  ...base,
  type: z.literal("session_end"),
  reason: z.enum(["client_exit", "idle_timeout", "max_duration", "max_commands", "error", "auth_failed"]),
  loginSuccess: z.boolean(),
});

export const SensorEvent = z.discriminatedUnion("type", [SessionStartEvent, AuthAttemptEvent, CommandEvent, TrapHitEvent, SessionEndEvent]);
export type SensorEvent = z.infer<typeof SensorEvent>;
export type SessionStartEvent = z.infer<typeof SessionStartEvent>;
export type AuthAttemptEvent = z.infer<typeof AuthAttemptEvent>;
export type CommandEvent = z.infer<typeof CommandEvent>;
export type TrapHitEvent = z.infer<typeof TrapHitEvent>;
export type SessionEndEvent = z.infer<typeof SessionEndEvent>;

export const EventBatch = z.object({
  events: z.array(SensorEvent).min(1).max(500),
});

export const SessionLabel = z.enum(["scanner", "script", "human", "ai_agent", "unknown"]);
export type SessionLabel = z.infer<typeof SessionLabel>;
