import ssh2 from 'ssh2';
import type { Session, SessionOptions } from './session';

// SSH listener (CCNA concept 4: SSH on port 22). Authentication happens in the
// SSH layer; every password attempt is recorded before the shell starts.

type SessionFactory = (base: Pick<SessionOptions, 'protocol' | 'srcIp' | 'srcPort' | 'clientVersion' | 'loginPrompt'>) => Session;

export interface ConnectionGuard {
  isBlocked(ip: string): boolean;
  reportRefused(ip: string, protocol: string): void;
}

export function startSshServer(port: number, hostKey: Buffer, createSession: SessionFactory, guard?: ConnectionGuard): ssh2.Server {
  const server = new ssh2.Server(
    // Real Cisco IOS identifies itself as "SSH-2.0-Cisco-1.25".
    { hostKeys: [hostKey], ident: 'Cisco-1.25' },
    (client, info) => {
      // A blocked IP is refused before it can even try to log in.
      if (guard?.isBlocked(info.ip)) {
        guard.reportRefused(info.ip, 'ssh');
        client.on('authentication', (ctx) => ctx.reject());
        client.on('error', () => {});
        return;
      }
      const session = createSession({
        protocol: 'ssh',
        srcIp: info.ip,
        srcPort: info.port,
        clientVersion: info.header.identRaw ?? null,
        loginPrompt: false,
      });

      client.on('authentication', (ctx) => {
        if (ctx.method === 'password') {
          if (session.recordAuth(ctx.username, ctx.password)) ctx.accept();
          else ctx.reject(['password']);
        } else {
          ctx.reject(['password']);
        }
      });

      client.on('ready', () => {
        client.on('session', (accept) => {
          const sshSession = accept();
          sshSession.on('pty', (acceptPty) => acceptPty?.());
          sshSession.on('window-change', (acceptChange) => acceptChange?.());
          sshSession.on('env', (acceptEnv) => acceptEnv?.());
          sshSession.on('shell', (acceptShell) => {
            const stream = acceptShell();
            session.attach(
              (text) => stream.write(text),
              () => {
                stream.end();
                client.end();
              },
            );
            stream.on('data', (data: Buffer) => session.feed(data.toString('utf8')));
          });
          sshSession.on('exec', async (acceptExec, _reject, req) => {
            const stream = acceptExec();
            stream.write(await session.runExec(req.command));
            stream.write('\r\n');
            stream.exit(0);
            stream.end();
            session.end('client_exit');
          });
        });
      });

      client.on('close', () => session.end('client_exit'));
      client.on('error', () => session.end('error'));
    },
  );
  server.listen(port, '0.0.0.0', () => console.log(`[ssh] listening on port ${port}`));
  return server;
}
