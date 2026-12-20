/* Generated from the Python event models (uv run honeyios-schema, then npm run gen:types). Do not edit. */

/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "SensorEvent".
 */
export type SensorEvent = SessionStartEvent | AuthAttemptEvent | CommandEvent | TrapHitEvent | SessionEndEvent;
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "SessionLabel".
 */
export type SessionLabel = "scanner" | "script" | "human" | "ai_agent" | "unknown";

export interface HoneyiosSchema {
  event: SensorEvent;
  label: SessionLabel;
}
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "SessionStartEvent".
 */
export interface SessionStartEvent {
  eventId: string;
  sessionId: string;
  sensorId: string;
  ts: string;
  type: "session_start";
  protocol: "ssh" | "telnet" | "local";
  srcIp: string;
  srcPort: number;
  clientVersion: string | null;
  region: string;
}
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "AuthAttemptEvent".
 */
export interface AuthAttemptEvent {
  eventId: string;
  sessionId: string;
  sensorId: string;
  ts: string;
  type: "auth_attempt";
  username: string;
  password: string;
  accepted: boolean;
}
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "CommandEvent".
 */
export interface CommandEvent {
  eventId: string;
  sessionId: string;
  sensorId: string;
  ts: string;
  type: "command";
  mode: "user" | "privileged" | "config" | "config-if";
  input: string;
  outputSource: "template" | "error" | "trap";
  outputChars: number;
  latencyMs: number;
  thinkMs: number | null;
  keystrokes: KeystrokeStats;
  violations: string[];
}
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "KeystrokeStats".
 */
export interface KeystrokeStats {
  chunks: number;
  medianInterKeyMs: number | null;
  backspaces: number;
}
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "TrapHitEvent".
 */
export interface TrapHitEvent {
  eventId: string;
  sessionId: string;
  sensorId: string;
  ts: string;
  type: "trap_hit";
  trapId: string;
  evidence: string;
}
/**
 * This interface was referenced by `HoneyiosSchema`'s JSON-Schema
 * via the `definition` "SessionEndEvent".
 */
export interface SessionEndEvent {
  eventId: string;
  sessionId: string;
  sensorId: string;
  ts: string;
  type: "session_end";
  reason: "client_exit" | "idle_timeout" | "max_duration" | "max_commands" | "error" | "auth_failed";
  loginSuccess: boolean;
}
