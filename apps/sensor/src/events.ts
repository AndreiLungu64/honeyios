import { appendFileSync } from 'node:fs';
import { SensorEvent } from '@honeyios/shared';

// Events are written to a local JSONL file first (nothing is lost if the collector is down),
// then uploaded in batches. Uploads are at-least-once; the collector ignores duplicate eventIds.

export class Uploader {
  private queue: SensorEvent[] = [];
  private timer: NodeJS.Timeout | null = null;
  private backoffMs = 2000;
  private sending = false;
  private static readonly MAX_QUEUE = 50_000;
  private static readonly BATCH = 200;

  constructor(private readonly url: string, private readonly token: string) {}

  enqueue(event: SensorEvent): void {
    this.queue.push(event);
    if (this.queue.length > Uploader.MAX_QUEUE) this.queue.splice(0, this.queue.length - Uploader.MAX_QUEUE);
    this.schedule(500);
  }

  private schedule(delay: number): void {
    if (this.timer) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.flush();
    }, delay);
  }

  async flush(): Promise<void> {
    if (this.sending || this.queue.length === 0) return;
    this.sending = true;
    const batch = this.queue.slice(0, Uploader.BATCH);
    try {
      const res = await fetch(`${this.url}/ingest/events`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', authorization: `Bearer ${this.token}` },
        body: JSON.stringify({ events: batch }),
        signal: AbortSignal.timeout(10_000),
      });
      if (!res.ok) throw new Error(`collector answered ${res.status}`);
      this.queue.splice(0, batch.length);
      this.backoffMs = 2000;
      if (this.queue.length > 0) this.schedule(0);
    } catch (err) {
      console.error(`[uploader] ${(err as Error).message}; retrying in ${this.backoffMs / 1000}s`);
      this.schedule(this.backoffMs);
      this.backoffMs = Math.min(this.backoffMs * 2, 60_000);
    } finally {
      this.sending = false;
    }
  }
}

export class EventSink {
  constructor(private readonly file: string, private readonly uploader: Uploader | null) {}

  emit(event: SensorEvent): void {
    const parsed = SensorEvent.parse(event);
    appendFileSync(this.file, `${JSON.stringify(parsed)}\n`);
    this.uploader?.enqueue(parsed);
  }

  async flush(): Promise<void> {
    await this.uploader?.flush();
  }
}
