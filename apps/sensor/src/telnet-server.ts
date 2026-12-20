import net from 'node:net';
import type { Session, SessionOptions } from './session';

// Telnet listener (CCNA concept 4: Telnet on port 23, unencrypted).
// The server asks the client to send every keystroke immediately (character mode),
// which also lets the sensor measure typing rhythm.

type SessionFactory = (base: Pick<SessionOptions, 'protocol' | 'srcIp' | 'srcPort' | 'clientVersion' | 'loginPrompt'>) => Session;

export interface ConnectionGuard {
  isBlocked(ip: string): boolean;
  reportRefused(ip: string, protocol: string): void;
}

const IAC = 255;
const SB = 250;
const SE = 240;
const WILL = 251;
const DONT = 254;
const ECHO = 1;
const SUPPRESS_GO_AHEAD = 3;

// Removes Telnet negotiation bytes from the stream; keeps state across chunks.
class TelnetFilter {
  private state: 'data' | 'iac' | 'option' | 'sub' | 'sub-iac' = 'data';

  filter(chunk: Buffer): Buffer {
    const out: number[] = [];
    for (const byte of chunk) {
      switch (this.state) {
        case 'data':
          if (byte === IAC) this.state = 'iac';
          else out.push(byte);
          break;
        case 'iac':
          if (byte === IAC) {
            out.push(IAC);
            this.state = 'data';
          } else if (byte === SB) this.state = 'sub';
          else if (byte >= WILL && byte <= DONT) this.state = 'option';
          else this.state = 'data';
          break;
        case 'option':
          this.state = 'data';
          break;
        case 'sub':
          if (byte === IAC) this.state = 'sub-iac';
          break;
        case 'sub-iac':
          this.state = byte === SE ? 'data' : 'sub';
          break;
      }
    }
    return Buffer.from(out);
  }
}

export function startTelnetServer(port: number, createSession: SessionFactory, guard?: ConnectionGuard): net.Server {
  const server = net.createServer((socket) => {
    const ip = socket.remoteAddress?.replace(/^::ffff:/, '') ?? 'unknown';
    if (guard?.isBlocked(ip)) {
      guard.reportRefused(ip, 'telnet');
      socket.destroy();
      return;
    }
    const session = createSession({
      protocol: 'telnet',
      srcIp: ip,
      srcPort: socket.remotePort ?? 0,
      clientVersion: null,
      loginPrompt: true,
    });
    const filter = new TelnetFilter();

    socket.write(Buffer.from([IAC, WILL, ECHO, IAC, WILL, SUPPRESS_GO_AHEAD]));
    session.attach(
      (text) => {
        if (!socket.destroyed) socket.write(text);
      },
      () => socket.end(),
    );
    socket.on('data', (data) => {
      const clean = filter.filter(data);
      if (clean.length > 0) session.feed(clean.toString('utf8'));
    });
    socket.on('close', () => session.end('client_exit'));
    socket.on('error', () => session.end('error'));
  });
  server.listen(port, '0.0.0.0', () => console.log(`[telnet] listening on port ${port}`));
  return server;
}
