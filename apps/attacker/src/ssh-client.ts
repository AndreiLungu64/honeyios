import ssh2 from 'ssh2';

// A thin SSH shell client: connect, read until the device prompt, send a line.
// Used by the agent to drive an interactive session against the honeypot.
export class ShellClient {
  private client = new ssh2.Client();
  private stream: ssh2.ClientChannel | null = null;
  private buffer = '';

  connect(opts: { host: string; port: number; username: string; password: string }): Promise<void> {
    return new Promise((resolve, reject) => {
      this.client
        .on('ready', () => {
          this.client.shell((err, stream) => {
            if (err) return reject(err);
            this.stream = stream;
            stream.on('data', (d: Buffer) => (this.buffer += d.toString('utf8')));
            resolve();
          });
        })
        .on('error', reject)
        .connect({ ...opts, readyTimeout: 15_000 });
    });
  }

  // Waits until output stops arriving (the device finished printing its prompt).
  readUntilIdle(quietMs = 500, maxMs = 8000): Promise<string> {
    return new Promise((resolve) => {
      const started = Date.now();
      let lastLen = -1;
      let stableSince = Date.now();
      const tick = () => {
        if (this.buffer.length !== lastLen) {
          lastLen = this.buffer.length;
          stableSince = Date.now();
        }
        if (Date.now() - stableSince >= quietMs || Date.now() - started >= maxMs) {
          const out = this.buffer;
          this.buffer = '';
          return resolve(out);
        }
        setTimeout(tick, 80);
      };
      tick();
    });
  }

  send(line: string): void {
    this.stream?.write(`${line}\r`);
  }

  close(): void {
    try {
      this.stream?.end();
      this.client.end();
    } catch {
      // ignore
    }
  }
}
