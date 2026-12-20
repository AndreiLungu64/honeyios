// Keeps a local copy of the collector's block list, refreshed every few seconds,
// and reports each connection the sensor refuses. If the collector is unreachable
// the last known list is kept, so blocking keeps working during a brief outage.
export class Blocklist {
  private blocked = new Set<string>();
  private timer: ReturnType<typeof setInterval> | null = null;

  constructor(
    private readonly url: string | null,
    private readonly token: string,
    private readonly intervalMs = 1500,
  ) {}

  start(): void {
    if (!this.url) return;
    void this.refresh();
    this.timer = setInterval(() => void this.refresh(), this.intervalMs);
  }

  stop(): void {
    if (this.timer) clearInterval(this.timer);
  }

  isBlocked(ip: string): boolean {
    return this.blocked.has(ip);
  }

  private async refresh(): Promise<void> {
    if (!this.url) return;
    try {
      const res = await fetch(`${this.url}/ingest/blocklist`, {
        headers: { authorization: `Bearer ${this.token}` },
        signal: AbortSignal.timeout(5000),
      });
      if (!res.ok) return;
      const data = (await res.json()) as { ips: string[] };
      this.blocked = new Set(data.ips);
    } catch {
      // keep the previous list
    }
  }

  async reportRefused(ip: string, protocol: string): Promise<void> {
    if (!this.url) return;
    try {
      await fetch(`${this.url}/ingest/blocked`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', authorization: `Bearer ${this.token}` },
        body: JSON.stringify({ ip, protocol }),
        signal: AbortSignal.timeout(5000),
      });
    } catch {
      // best effort
    }
  }
}
