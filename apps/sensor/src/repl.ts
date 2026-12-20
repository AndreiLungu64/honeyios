import { createRuntime } from './runtime';

// Local console for development: talk to the fake router without SSH or Telnet.
// Events are still recorded (protocol "local"). Ctrl-C twice to quit.

const { createSession, sink } = createRuntime();
const session = createSession({ protocol: 'local', srcIp: '127.0.0.1', srcPort: 0, clientVersion: null, loginPrompt: false });

let lastCtrlC = 0;
session.attach(
  (text) => process.stdout.write(text),
  async () => {
    await sink.flush();
    process.stdout.write('\r\n[session closed]\r\n');
    process.exit(0);
  },
);

if (process.stdin.isTTY) process.stdin.setRawMode(true);
process.stdin.setEncoding('utf8');
process.stdin.on('data', (data: string) => {
  if (data === '\x03') {
    if (Date.now() - lastCtrlC < 1000) session.end('client_exit');
    lastCtrlC = Date.now();
  }
  session.feed(data);
});
