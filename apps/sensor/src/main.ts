import { sensorConfig } from './config';
import { loadHostKey } from './hostkey';
import { createRuntime } from './runtime';
import { startSshServer } from './ssh-server';
import { startTelnetServer } from './telnet-server';

const { createSession, sink, tokens, blocklist, guard } = createRuntime();

console.log(`[sensor] ${sensorConfig.sensorId} (${sensorConfig.region})`);
console.log(`[sensor] trap tokens: ${JSON.stringify(tokens)}`);
console.log(`[sensor] collector: ${sensorConfig.collectorUrl ?? 'none (local file only)'}`);

blocklist.start();
const ssh = startSshServer(sensorConfig.sshPort, loadHostKey(), createSession, guard);
const telnet = startTelnetServer(sensorConfig.telnetPort, createSession, guard);

async function shutdown() {
  console.log('[sensor] shutting down');
  blocklist.stop();
  ssh.close();
  telnet.close();
  await sink.flush();
  process.exit(0);
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
