import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { rMultiple } from './format';
import { LADDER_NOTES, LadderInput, ladderGeometry } from './price-ladder.geometry';
import { PriceLadder, ladderSummary } from './price-ladder';
import { componentCss } from './testing/component-css';

/* Long: stop 96, entry 100, target 110. Short: its mirror about 100 (stop 104, target 90): a long price p and a short
 * price 200 - p sit at the same place on the bar, so every case reads the same on both sides (spec: "tested for a long
 * and a short"). */
const LONG: LadderInput = { status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 };
const SHORT: LadderInput = { status: 'ACTIVE', direction: 'bearish', entry: 100, stop_loss: 104, risk_stop: 104, target: 90 };
const SIDES = [
  { side: 'long', row: LONG, at: (p: number) => p, stop: '96.00', target: '110.00' },
  { side: 'short', row: SHORT, at: (p: number) => 200 - p, stop: '104.00', target: '90.00' },
] as const;

function render(row: LadderInput, price: number | null, kind: 'live' | 'prev_close' = 'live', liveR: number | null = null) {
  const fixture = TestBed.createComponent(PriceLadder);
  fixture.componentRef.setInput('geometry', ladderGeometry(row, price, kind));
  fixture.componentRef.setInput('liveR', liveR);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}
const leftOf = (el: Element | null) => (el as HTMLElement | null)?.style.left ?? null;

describe.each(SIDES)('sb-price-ladder, $side (v277 §2.4, correction 5)', ({ row, at, stop, target }) => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('between the levels: a live marker and the entry tick on one stop-left, target-right axis', () => {
    const el = render(row, at(103));
    expect(el.getAttribute('data-kind')).toBe('standard');
    expect(leftOf(el.querySelector('.marker.live'))).toBe('50%');
    expect(leftOf(el.querySelector('.tick'))).toBe('28.6%');
    expect(el.querySelector('.cap')).toBeNull();
    expect(el.querySelector('.notes')).toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label'))
      .toBe(`Stop ${stop}, Target ${target}, price at 50% of the way`);
  });

  it('past the stop: the marker sits on the left end, a stop cap and the words', () => {
    const el = render(row, at(94));
    expect(leftOf(el.querySelector('.marker'))).toBe('0%');
    expect(el.querySelector('.cap.cap-stop')).not.toBeNull();
    expect(el.querySelector('.cap-target')).toBeNull();
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.pastStop);
  });

  it('past the target: the marker sits on the right end, a target cap and the words', () => {
    const el = render(row, at(112));
    expect(leftOf(el.querySelector('.marker'))).toBe('100%');
    expect(el.querySelector('.cap.cap-target')).not.toBeNull();
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.pastTarget);
  });

  it('after TP1: the working stop is the left end and the ladder says "Stop moved"', () => {
    const el = render({ ...row, status: 'PARTIAL', stop_loss: at(100) }, at(105));
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.stopMoved);
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toMatch(/^Stop 100\.00, /);
  });

  it('a trailing runner: no entry tick, "Trailing, no target", trailing stop and best price named', () => {
    const el = render({ ...row, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(112) }, at(108));
    expect(el.getAttribute('data-kind')).toBe('trailing');
    expect(el.querySelector('.tick')).toBeNull();
    expect(leftOf(el.querySelector('.marker.live'))).toBe('50%');
    expect(el.querySelector('.notes')!.textContent!.trim()).toBe(LADDER_NOTES.trailing);
    const label = el.querySelector('.track')!.getAttribute('aria-label')!;
    expect(label).toContain('Trailing stop');
    expect(label).toContain('Best price');
  });

  it('a previous close: a hollow marker, never the live one, and the sentence says so', () => {
    const el = render(row, at(103), 'prev_close');
    expect(el.querySelector('.marker.hollow')).not.toBeNull();
    expect(el.querySelector('.marker.live')).toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toContain('previous close at 50% of the way');
  });

  it('no price: no marker at all, the levels and the entry still drawn', () => {
    const el = render(row, null);
    expect(el.querySelector('.marker')).toBeNull();
    expect(el.querySelector('.tick')).not.toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toBe(`Stop ${stop}, Target ${target}, no price`);
  });
});

describe('sb-price-ladder: live R beside the bar', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('hides the visible notes from a screen reader: the track label already says them', () => {
    expect(render(LONG, 94).querySelector('.notes')!.getAttribute('aria-hidden')).toBe('true');
  });

  it('prints the live R after the bar when given, and nothing when not', () => {
    expect(render(LONG, 103, 'live', 1.2).querySelector('.r')!.textContent!.trim()).toBe(rMultiple(1.2));
    expect(render(LONG, 103, 'live', -0.5).querySelector('.r')!.textContent!.trim()).toBe(rMultiple(-0.5));
    expect(render(LONG, 103).querySelector('.r')).toBeNull();
  });
});

describe('ladderSummary', () => {
  it.each([
    ['live', 'price shown'],
    ['prev_close', 'previous close shown'],
  ] as const)('claims no share of the way without both ends (%s, trailing runner with no best price)', (kind, words) => {
    const g = ladderGeometry({ ...LONG, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: 104 }, 108, kind);
    expect(g.right).toBeNull();
    expect(ladderSummary(g)).toBe(`Trailing stop 104.00, ${words}. ${LADDER_NOTES.trailing}`);
  });

  it('joins the notes after the levels and the position', () => {
    const g = ladderGeometry({ ...LONG, status: 'PARTIAL', stop_loss: 100 }, 99, 'live');
    expect(ladderSummary(g)).toBe(`Stop 100.00, Target 110.00, price at 0% of the way. ${LADDER_NOTES.pastStop}. ${LADDER_NOTES.stopMoved}`);
  });
});

describe('sb-price-ladder styles', () => {
  const css = componentCss('app/ui/price-ladder.ts');

  it('keeps the track a thin pill that does not clip its marker or caps', () => {
    expect(css).toMatch(/\.track \{[^}]*border-radius:\s*var\(--pill-radius\)/);
    expect(css).not.toMatch(/\.track \{[^}]*overflow:\s*hidden/);
  });

  it('paints the caps above the marker, which sits on the same end when the price is past it', () => {
    expect(css).toMatch(/\.cap \{[^}]*z-index:\s*1/);
  });

  it('draws the hollow marker neutral and the caps in the level colours', () => {
    expect(css).toMatch(/\.marker\.hollow \{[^}]*border:\s*1px solid var\(--text-muted\)/);
    expect(css).toMatch(/\.cap-stop \{[^}]*background:\s*var\(--neg\)/);
    expect(css).toMatch(/\.cap-target \{[^}]*background:\s*var\(--pos\)/);
  });

  it('moves nothing and reads no warning colour (§2.6, the warn gate)', () => {
    expect(css).not.toMatch(/transition|animation/);
    expect(css).not.toContain('--warn');
  });
});

describe('sb-price-ladder in a browser (V277-35b fix round)', () => {
  const css = componentCss('app/ui/price-ladder.ts');

  it('keeps the marker and the stop cap inside its own box: the track is inset by the marker\'s half width', () => {
    expect(css.match(/\.track \{[^}]*\}/)![0]).toMatch(/margin-inline:\s*var\(--space-4\)/);
  });

  it('draws the track in a colour a highlighted row does not use (that row is --surface-raised)', () => {
    expect(css.match(/\.track \{[^}]*\}/)![0]).toMatch(/background:\s*var\(--border-strong\)/);
  });

  it('wraps its words under the bar on a card, never the live R', () => {
    expect(css).toMatch(/@container table \(max-width: 639px\) \{\s*:host \{[^}]*flex-wrap:\s*wrap[^}]*white-space:\s*normal/);
    expect(css.match(/\.r \{[^}]*\}/)![0]).toMatch(/white-space:\s*nowrap/);
  });
});

describe('sb-price-ladder in a narrow table row (V277-53b)', () => {
  it('keeps the bar and live R on one line in a row from 640, however narrow the table', () => {
    expect(componentCss('app/ui/price-ladder.ts')).toMatch(
      /@media \(min-width: 640px\) \{\s*:host-context\(tbody tr\.row\) \{[^}]*flex-wrap:\s*nowrap[^}]*white-space:\s*nowrap/);
  });
});

describe('sb-price-ladder without its words (a table row)', () => {
  it('draws no words and still says them to a screen reader', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(PriceLadder);
    const geometry = ladderGeometry({ status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 }, 94, 'live');
    f.componentRef.setInput('geometry', geometry);
    f.componentRef.setInput('words', false);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('.notes')).toBeNull();
    expect(el.querySelector('.cap-stop')).not.toBeNull();
    expect(el.querySelector('.track')!.getAttribute('aria-label')).toContain(LADDER_NOTES.pastStop);
  });
});
