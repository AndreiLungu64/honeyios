import { applyTraps, buildTraps, defaultPersona, randomTrapTokens } from '@honeyios/ios-emulator';
import { AuthPolicy } from './auth';
import { Blocklist } from './blocklist';
import { DATA_DIR, sensorConfig } from './config';
import { EventSink, Uploader } from './events';
import { Session, type SessionOptions } from './session';

// Shared setup for the network sensor and the local REPL.
export function createRuntime() {
  const tokens = randomTrapTokens();
  const traps = buildTraps(tokens);
  const persona = applyTraps(defaultPersona, traps);
  const uploader = sensorConfig.collectorUrl ? new Uploader(sensorConfig.collectorUrl, sensorConfig.collectorToken) : null;
  const sink = new EventSink(`${DATA_DIR}events-${sensorConfig.sensorId}.jsonl`, uploader);
  const auth = new AuthPolicy(sensorConfig.acceptAfterAttempts);
  const blocklist = new Blocklist(sensorConfig.collectorUrl, sensorConfig.collectorToken);
  const guard = {
    isBlocked: (ip: string) => blocklist.isBlocked(ip),
    reportRefused: (ip: string, protocol: string) => void blocklist.reportRefused(ip, protocol),
  };

  const createSession = (base: Pick<SessionOptions, 'protocol' | 'srcIp' | 'srcPort' | 'clientVersion' | 'loginPrompt'>) =>
    new Session({
      ...base,
      sensorId: sensorConfig.sensorId,
      region: sensorConfig.region,
      persona,
      traps,
      sink,
      auth,
      limits: sensorConfig.limits,
    });

  return { createSession, sink, tokens, blocklist, guard };
}
