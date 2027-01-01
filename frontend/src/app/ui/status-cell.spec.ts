import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { rMultiple } from './format';
import { NO_PRICE_REASON } from './position-format';
import { LADDER_NOTES } from './price-ladder.geometry';
import { PERFORMANCE_CAVEAT } from './stat-tile';
import { STATUS_ENDS_HINT, STATUS_STALE_HINT, StatusCell, partialOpenTitle, statusWords } from './status-cell';
import { componentCss } from './testing/component-css';

/** A long held at 103: stop 96, entry 100, target 110, so the price is half way along the ladder. */
const live = {
  status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110,
  current_price: 103, price_kind: 'live', progress_band: 'toward_target', current_price_stale: false,
};
const TRAILING = { ...live, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: 104, runner_best: 112,
  current_price: 108, banked_fraction: 0.5, stop_pnl_pct: 1.25, best_pnl_pct: 6 };

function render(row: Record<string, unknown>) {
  const f = TestBed.createComponent(StatusCell);
  f.componentRef.setInput('row', row);
  f.detectChanges();
  return f.nativeElement as HTMLElement;
}

describe('StatusCell', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('signs a negative trailing stop and best P&L with the true minus; zero and positive unchanged', () => {
    const neg = render({ ...TRAILING, stop_pnl_pct: -2.34, best_pnl_pct: -0.04 });
    expect(neg.querySelector('.end.neg')!.textContent).toBe('−2.3%');
    // v240 Decision 10: a best P&L of −0.04 rounds to zero at one decimal,
    // so it prints unsigned.
    expect(neg.querySelector('.end.pos')!.textContent).toBe('0.0%');
    expect(neg.querySelector('.end.neg')!.textContent).not.toContain('-');
    const zero = render({ ...TRAILING, stop_pnl_pct: 0, best_pnl_pct: 6 });
    expect(zero.querySelector('.end.neg')!.textContent).toBe('0.0%');
  });

  it('adds no icons to an ordinary PARTIAL row with a TP2 bar', () => {
    const el = render({ ...live, status: 'PARTIAL', bar_kind: 'progress', banked_fraction: 0.5 });
    expect([...el.querySelectorAll('sb-icon')].filter((i) => !i.closest('sb-hint')).length).toBe(0);
  });

  it('puts the open share in the partial icon tooltip instead', () => {
    expect(partialOpenTitle({ status: 'PARTIAL', banked_fraction: 0.5 })).toBe('Partially closed -- 50% still open');
    expect(partialOpenTitle({ status: 'ACTIVE', banked_fraction: null })).toBeNull();
  });

  it('shows the chip alone for a trade that has not opened', () => {
    const el = render({ ...live, status: 'PENDING', progress_pct: null, progress_band: null });
    expect(el.querySelector('.fill')).toBeNull();
    expect(el.textContent).toContain('PENDING');
  });

  // -- current_price_stale (2026-09-18, the MRNA incident) ------------------
  // A fast_info fallback echoed yesterday's close during premarket and the
  // bar read "Near stop-loss" for a position that never touched it. The bar
  // still draws at its real, computed position -- this only adds a visible
  // "the number behind this might be delayed" flag beside it.

  it('shows a delayed flag on a live bar built from a stale price', () => {
    const el = render({ ...live, current_price_stale: true });
    expect(el.textContent).toContain('delayed');
  });

  it('shows no delayed flag on a live bar built from a fresh price', () => {
    const el = render({ ...live, current_price_stale: false });
    expect(el.querySelector('.stale')).toBeNull();
  });

  it('explains the two trailing P&L ends in one hint, not two titles (v194 A3)', () => {
    const el = render(TRAILING);
    expect(el.querySelector('.end[title]')).toBeNull();
    expect(el.querySelector('sb-hint [role="tooltip"]')!.textContent!.trim()).toBe(STATUS_ENDS_HINT);
  });

  it('explains a delayed price in a hint beside the word', () => {
    const el = render({ ...live, current_price_stale: true });
    expect(el.querySelector('.stale')!.hasAttribute('title')).toBe(false);
    expect(el.querySelector('.stale')!.textContent!.trim()).toBe('delayed');
    expect(el.querySelector('.stale + sb-hint [role="tooltip"]')!.textContent!.trim()).toBe(STATUS_STALE_HINT);
  });
});

describe('status cell on one baseline (v179 layout audit)', () => {
  const srcCss = componentCss('app/ui/status-cell.ts');

  it('sets the cell on the text baseline; the textless track, now the ladder\'s, is centred', () => {
    expect(srcCss.match(/\.cell \{[^}]*\}/)![0]).toMatch(/align-items:\s*baseline/);
    expect(componentCss('app/ui/price-ladder.ts')).toMatch(/\.track \{[^}]*align-self:\s*center/);
  });

  it('wraps only the no-bar cell (hint + reason): the bar cell keeps dot, track and percentage on one line', () => {
    expect(srcCss.match(/\.cell \{[^}]*\}/)![0]).not.toMatch(/flex-wrap/);
    expect(srcCss).toMatch(/\.cell\.no-bar \{[^}]*flex-wrap:\s*wrap/);
  });
});

describe('STATUS_ENDS_HINT copy (A4 audit)', () => {
  it('says the two ends are percent of the entry price, on the paper, gross, pre-tax basis', () => {
    expect(STATUS_ENDS_HINT).toContain('per share from the original entry');
    expect(STATUS_ENDS_HINT).toContain(PERFORMANCE_CAVEAT);
  });
});

describe('partialOpenTitle on a closed later leg', () => {
  it('has no title: the leg label, not an icon, marks a closed leg (v194 B3)', () => {
    expect(partialOpenTitle({ status: 'CLOSED', banked_fraction: null })).toBeNull();
  });
});

const ladder = (el: HTMLElement) => el.querySelector('sb-price-ladder');
const markerLeft = (el: HTMLElement) => el.querySelector<HTMLElement>('sb-price-ladder .marker')?.style.left ?? null;

describe('StatusCell draws the price ladder (v277 §2.4, correction 5)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('draws the band dot and the ladder for a live position, the price half way', () => {
    const el = render(live);
    expect(el.querySelector('.dot')!.classList).toContain('toward_target');
    expect(ladder(el)!.getAttribute('data-kind')).toBe('standard');
    expect(markerLeft(el)).toBe('50%');
    expect(el.querySelector('.fill, .pct, .track[role=progressbar]')).toBeNull();
  });

  it('draws a short the same way: stop on the left, target on the right', () => {
    expect(markerLeft(render({ ...live, direction: 'bearish', stop_loss: 104, risk_stop: 104, target: 90, current_price: 97 }))).toBe('50%');
  });

  it('prints no words beside the bar (width decision): the caps and the screen-reader sentence keep them', () => {
    const past = render({ ...live, current_price: 94 });
    expect(past.querySelector('.notes')).toBeNull();
    expect(past.querySelector('.cap-stop')).not.toBeNull();
    expect(past.querySelector('.track')!.getAttribute('aria-label')).toContain(LADDER_NOTES.pastStop);
  });

  it('hands the same words to the row detail', () => {
    expect(statusWords({ ...live, status: 'PARTIAL', stop_loss: 100, current_price: 105 } as never)).toBe(LADDER_NOTES.stopMoved);
    expect(statusWords({ ...live, current_price: 94 } as never)).toBe(LADDER_NOTES.pastStop);
    expect(statusWords(TRAILING as never)).toBe(LADDER_NOTES.trailing);
    expect(statusWords(live as never)).toBeNull();
    expect(statusWords({ ...live, status: 'PENDING', current_price: 94 } as never)).toBeNull();
  });

  it('keeps the dot still: no pulse period on it and no animation in its styles (§2.6)', () => {
    expect(render(live).querySelector('.dot')!.hasAttribute('style')).toBe(false);
    expect(componentCss('app/ui/status-cell.ts')).not.toMatch(/animation/);
  });

  it('a previous close: neutral dot, hollow marker, whatever band arrives', () => {
    const el = render({ ...live, price_kind: 'prev_close', current_price: 97, progress_band: 'toward_stop' });
    expect(el.querySelector('.dot')!.classList).toContain('neutral');
    expect(el.querySelector('.dot')!.classList).not.toContain('toward_stop');
    expect(el.querySelector('sb-price-ladder .marker.hollow')).not.toBeNull();
  });

  it('prints the live R beside the ladder', () => {
    expect(render({ ...live, r_multiple: 0.75 }).querySelector('sb-price-ladder .r')!.textContent!.trim()).toBe(rMultiple(0.75));
    expect(render(live).querySelector('sb-price-ladder .r')).toBeNull();
  });

  it('a trailing runner draws the ladder with P&L at both ends and no icon, never the missing-data chip', () => {
    const el = render(TRAILING);
    expect(ladder(el)!.getAttribute('data-kind')).toBe('trailing');
    expect(el.querySelector('sb-status-indicator')).toBeNull();
    expect(el.querySelector('.hint')).toBeNull();
    expect(el.querySelector('.notes')).toBeNull();
    expect(el.querySelector('.end.neg')!.textContent).toBe('+1.3%');
    expect(el.querySelector('.end.pos')!.textContent).toBe('+6.0%');
    expect([...el.querySelectorAll('sb-icon')].filter((i) => !i.closest('sb-hint')).length).toBe(0);
    expect(el.textContent).not.toContain('open');
  });

  it('a trailing runner with no best price still draws', () => {
    expect(ladder(render({ ...TRAILING, runner_best: null, best_pnl_pct: null }))!.getAttribute('data-kind')).toBe('trailing');
  });
});

describe('StatusCell without a price or without a position', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  const unpriced = { ...live, current_price: null, last_close: null };

  it('a held row with levels and no price: the ladder without a marker, and "no price yet" with why', () => {
    for (const status of ['ACTIVE', 'PARTIAL']) {
      const el = render({ ...unpriced, status });
      expect(ladder(el)).not.toBeNull();
      expect(el.querySelector('sb-price-ladder .marker')).toBeNull();
      expect(el.querySelector('.hint')!.textContent!.trim()).toBe('no price yet');
      expect(el.querySelector('.reason')!.textContent!.trim()).toBe(NO_PRICE_REASON);
    }
  });

  it('"no price yet" also on a trailing runner with no price at all', () => {
    expect(render({ ...TRAILING, current_price: null, last_close: null }).querySelector('.hint')!.textContent!.trim()).toBe('no price yet');
  });

  it('a held row with a cached close, or with no current_price field, says "no price"', () => {
    expect(render({ ...unpriced, last_close: 36.86 }).querySelector('.hint')!.textContent!.trim()).toBe('no price');
    const noField: Partial<typeof live> = { ...live };
    delete noField.current_price;
    expect(render(noField).querySelector('.hint')!.textContent!.trim()).toBe('no price');
    expect(render(noField).querySelector('.reason')).toBeNull();
  });

  it.each(['PENDING', 'CLOSED', 'CANCELLED', 'EXPIRED'])('a %s row keeps the bare chip, levels and price or not', (status) => {
    const el = render({ ...live, status });
    expect(ladder(el)).toBeNull();
    expect(el.textContent).toContain(status);
    expect(el.querySelector('.hint')).toBeNull();
  });

  it('a held row without stop or target keeps the chip, saying "no price" only when the price is missing too', () => {
    const levelless = { status: 'ACTIVE', progress_band: null, current_price_stale: false };
    expect(ladder(render({ ...levelless, current_price: 103 }))).toBeNull();
    expect(render({ ...levelless, current_price: 103 }).querySelector('.hint')).toBeNull();
    expect(render(levelless).querySelector('.hint')!.textContent!.trim()).toBe('no price');
  });
});

describe('status cell in a browser (V277-35b fix round)', () => {
  const css = componentCss('app/ui/status-cell.ts');

  it('never breaks an end figure', () => {
    expect(css.match(/\.end \{[^}]*\}/)![0]).toMatch(/white-space:\s*nowrap/);
  });

  it('wraps the ladder cell on a card so it stays within the card', () => {
    expect(css).toMatch(/@container table \(max-width: 639px\) \{\s*\.cell \{[^}]*flex-wrap:\s*wrap/);
  });

  // V277-53b: a table at 1024 beside the live dock is under 640px, so the card's wrap reached its rows.
  it('does not wrap the ladder cell in a table row from 640, however narrow the table', () => {
    expect(css).toMatch(/@media \(min-width: 640px\) \{\s*:host-context\(tbody tr\.row\) \.cell \{[^}]*flex-wrap:\s*nowrap/);
  });

  it('is one line in a row from 640, the chip and its reason included (§2.4)', () => {
    expect(css).toMatch(/@container table \(min-width: 640px\) \{\s*\.cell\.no-bar \{[^}]*flex-wrap:\s*nowrap/);
  });
});
