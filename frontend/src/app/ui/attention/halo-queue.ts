export const HALO_LIMIT = 3;

interface Waiting { key: string; priority: number; start: () => void; order: number }

/** Spec v253 §2.2: three at once; a freed slot goes by priority, then age; no pre-emption. */
export class HaloQueue {
  private readonly running: string[] = [];
  private queued: Waiting[] = [];
  private order = 0;

  constructor(private readonly limit = HALO_LIMIT) {}

  request(key: string, priority: number, start: () => void): void {
    if (this.running.includes(key) || this.queued.some((w) => w.key === key)) return;
    if (this.running.length < this.limit) {
      this.running.push(key);
      start();
      return;
    }
    this.queued.push({ key, priority, start, order: this.order++ });
    this.queued.sort((a, b) => b.priority - a.priority || a.order - b.order);
  }

  release(key: string): void {
    this.queued = this.queued.filter((w) => w.key !== key);
    const at = this.running.indexOf(key);
    if (at < 0) return;
    this.running.splice(at, 1);
    const next = this.queued.shift();
    if (next) {
      this.running.push(next.key);
      next.start();
    }
  }

  active(): readonly string[] { return [...this.running]; }
  waiting(): readonly string[] { return this.queued.map((w) => w.key); }
}
