import { inject } from '@angular/core';

import { TradeRow } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { CLOCK } from '../clock';
import { AttentionCue, eventCue, rowCue } from './attention';
import { AttentionService } from './attention.service';

/**
 * Spec v253 §2: the cue a trade row shows now. It reads the session, the
 * clock and the seen-store as signals, so a template that calls it redraws
 * when any of them moves. `events = false` drops the event cues (a detail
 * page marks its event seen on open) and keeps near stop and stale. Call in
 * an injection context.
 */
export function injectRowCue(windowS: number, events = true): (row: TradeRow) => AttentionCue | null {
  const live = inject(LiveValuesStore);
  const clock = inject(CLOCK);
  const attention = inject(AttentionService);
  const seen = events ? (cue: AttentionCue) => attention.isSeen(cue) : () => true;
  return (row) => rowCue(row, live.status(), clock(), windowS, seen);
}

/** Opening a row (activate, drawer, detail) marks its event seen (§2.2); a seen event is not rewritten. */
export function markOpened(attention: AttentionService, row: TradeRow | null): void {
  const cue = row ? eventCue(row) : null;
  if (cue && !attention.isSeen(cue)) attention.markSeen(cue);
}

/** Handoff 16: on a first run the first answer to each distinct query is history; a later refresh of it is news. */
export class FirstLoadSeed {
  private readonly done = new Set<string>();

  constructor(private readonly attention: AttentionService) {}

  seed(query: unknown, rows: readonly TradeRow[]): void {
    const key = JSON.stringify(query ?? null);
    if (this.done.has(key)) return;
    this.done.add(key);
    this.attention.seedIfFirstRun(rows.map(eventCue).filter((cue): cue is AttentionCue => cue !== null));
  }
}
