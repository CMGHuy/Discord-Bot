import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EXIT_FALLBACK_MS } from '../motion/exit';
import {
  EMPTY_ROW_DIFF,
  ROW_ENTER_MS,
  foldForLeave,
  playRowEnter,
  playRowLeave,
  rowMotionDiff,
} from './row-motion';

/* Spec v256 §1 "List insert" / "List remove", D3; index Handoff 5-7. */
describe('rowMotionDiff (v256 Handoff 5)', () => {
  it('animates nothing on a first render or when the table empties', () => {
    expect(rowMotionDiff([], ['a', 'b'])).toBe(EMPTY_ROW_DIFF);
    expect(rowMotionDiff(['a', 'b'], [])).toBe(EMPTY_ROW_DIFF);
    expect(rowMotionDiff([], [])).toBe(EMPTY_ROW_DIFF);
  });

  it('animates nothing when no key survives: a page, sort-replaced page or scope change', () => {
    expect(rowMotionDiff(['a', 'b'], ['c', 'd'])).toBe(EMPTY_ROW_DIFF);
    expect(EMPTY_ROW_DIFF.live).toBe(false);
    expect([...EMPTY_ROW_DIFF.entering, ...EMPTY_ROW_DIFF.leaving]).toEqual([]);
  });

  it('names the keys that arrive and leave in a live change', () => {
    const diff = rowMotionDiff(['a', 'b', 'c'], ['d', 'a', 'c']);
    expect(diff.live).toBe(true);
    expect([...diff.entering]).toEqual(['d']);
    expect([...diff.leaving]).toEqual(['b']);
  });

  it('is live but moves nothing when the same keys re-render in another order', () => {
    const diff = rowMotionDiff(['a', 'b'], ['b', 'a']);
    expect(diff.live).toBe(true);
    expect(diff.entering.size).toBe(0);
    expect(diff.leaving.size).toBe(0);
  });

  it('treats a key that changes during a refresh as one leave and one enter', () => {
    const diff = rowMotionDiff(['a:0', 'b:0'], ['a:0', 'b:1']);
    expect([...diff.leaving]).toEqual(['b:0']);
    expect([...diff.entering]).toEqual(['b:1']);
  });
});

function animationEnd(target: Element, animationName: string): Event {
  const event = new Event('animationend', { bubbles: true });
  Object.defineProperty(event, 'animationName', { value: animationName });
  target.dispatchEvent(event);
  return event;
}

describe('playRowEnter (v256 Handoff 6)', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("adds row-enter and takes it off at the row's own sb-row-tint end", () => {
    const row = document.createElement('tr');
    const cell = row.appendChild(document.createElement('td'));
    playRowEnter(row);
    expect(row.classList.contains('row-enter')).toBe(true);
    animationEnd(cell, 'sb-row-tint'); // a child's: ignored
    animationEnd(row, 'sb-row-in'); // the shorter slide: ignored
    expect(row.classList.contains('row-enter')).toBe(true);
    animationEnd(row, 'sb-row-tint');
    expect(row.classList.contains('row-enter')).toBe(false);
  });

  it('takes the class off after ROW_ENTER_MS + 100 when no animationend comes', () => {
    const row = document.createElement('li');
    playRowEnter(row);
    vi.advanceTimersByTime(ROW_ENTER_MS + 99);
    expect(row.classList.contains('row-enter')).toBe(true);
    vi.advanceTimersByTime(1);
    expect(row.classList.contains('row-enter')).toBe(false);
  });

  it('cancels at once', () => {
    const row = document.createElement('tr');
    const cancel = playRowEnter(row);
    cancel();
    expect(row.classList.contains('row-enter')).toBe(false);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('times the class to the tint in the motion home', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    expect(motion).toContain(`sb-row-tint ${ROW_ENTER_MS}ms`);
  });
});

function tableRow(): { row: HTMLTableRowElement; cells: HTMLTableCellElement[]; contents: Node[] } {
  const table = document.createElement('table');
  const row = table.createTBody().insertRow();
  const cells = [row.insertCell(), row.insertCell()];
  const button = document.createElement('button');
  button.textContent = 'Close';
  cells[0].append('AAPL ', button);
  cells[1].textContent = '4.2';
  cells.forEach((cell) => { cell.style.padding = '6px 10px'; cell.style.verticalAlign = 'middle'; });
  document.body.append(table);
  return { row, cells, contents: [...cells[0].childNodes] };
}

describe('foldForLeave (v256 Handoff 7)', () => {
  afterEach(() => { document.body.innerHTML = ''; vi.restoreAllMocks(); });

  it('wraps every cell in fold > inner > pad and keeps the same child nodes', () => {
    const { row, cells, contents } = tableRow();
    foldForLeave(row);
    for (const cell of cells) {
      expect(cell.children).toHaveLength(1);
      expect(cell.firstElementChild?.className).toBe('row-fold');
      expect(cell.querySelector(':scope > .row-fold > .row-fold-inner > .row-fold-pad')).not.toBeNull();
    }
    expect([...cells[0].querySelector('.row-fold-pad')!.childNodes]).toEqual(contents);
    expect(cells[1].querySelector('.row-fold-pad')!.textContent).toBe('4.2');
  });

  it("moves the cell's padding onto the pad", () => {
    const { row, cells } = tableRow();
    foldForLeave(row);
    const pad = cells[0].querySelector<HTMLElement>('.row-fold-pad')!;
    expect([pad.style.paddingTop, pad.style.paddingRight, pad.style.paddingBottom, pad.style.paddingLeft])
      .toEqual(['6px', '10px', '6px', '10px']);
  });

  it("keeps centred content where it was by splitting the cell's slack", () => {
    const { row, cells } = tableRow();
    cells.forEach((cell) => Object.defineProperty(cell, 'clientHeight', { configurable: true, value: 40 }));
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(28);
    foldForLeave(row);
    const pad = cells[0].querySelector<HTMLElement>('.row-fold-pad')!;
    expect([pad.style.paddingTop, pad.style.paddingBottom]).toEqual(['12px', '12px']);
  });

  it('puts the slack below top-aligned content', () => {
    const { row, cells } = tableRow();
    cells[0].style.verticalAlign = 'top';
    Object.defineProperty(cells[0], 'clientHeight', { configurable: true, value: 40 });
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(28);
    foldForLeave(row);
    const pad = cells[0].querySelector<HTMLElement>('.row-fold-pad')!;
    expect([pad.style.paddingTop, pad.style.paddingBottom]).toEqual(['6px', '18px']);
  });

  it('wraps once when called twice', () => {
    const { row, cells } = tableRow();
    foldForLeave(row);
    foldForLeave(row);
    expect(cells[0].querySelectorAll('.row-fold')).toHaveLength(1);
  });

  it("wraps a compact card's button and attention chip together", () => {
    const li = document.createElement('li');
    const hit = li.appendChild(document.createElement('button'));
    const chip = li.appendChild(document.createElement('span'));
    chip.className = 'att-chip';
    document.body.append(li);
    foldForLeave(li);
    const pad = li.querySelector(':scope > .row-fold > .row-fold-inner > .row-fold-pad')!;
    expect([...pad.children]).toEqual([hit, chip]);
  });
});

describe('playRowLeave (v256 Handoff 7, D3)', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => { vi.useRealTimers(); document.body.innerHTML = ''; });

  it('without motion removes at once: no fold, no class, no inert', () => {
    const { row } = tableRow();
    const done = vi.fn();
    playRowLeave(row, false, done);
    expect(done).toHaveBeenCalledTimes(1);
    expect(row.querySelector('.row-fold')).toBeNull();
    expect(row.classList.contains('row-leave')).toBe(false);
    expect(row.hasAttribute('inert')).toBe(false);
  });

  it('folds, goes inert and plays row-leave, then calls done once', () => {
    const { row } = tableRow();
    const done = vi.fn();
    playRowLeave(row, true, done);
    expect(row.querySelector('.row-fold')).not.toBeNull();
    expect(row.hasAttribute('inert')).toBe(true);
    expect(row.classList.contains('row-leave')).toBe(true);
    expect(done).not.toHaveBeenCalled();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    expect(done).toHaveBeenCalledTimes(1);
    expect(row.classList.contains('row-leave')).toBe(false);
  });

  it("ends a row removed mid-insert as a leave: row-enter comes off first", () => {
    const { row } = tableRow();
    playRowEnter(row);
    playRowLeave(row, true, () => undefined);
    expect(row.classList.contains('row-enter')).toBe(false);
    expect(row.classList.contains('row-leave')).toBe(true);
  });

  it("finishes on the row's own sb-row-out end, before the fallback", () => {
    const { row } = tableRow();
    const done = vi.fn();
    playRowLeave(row, true, done);
    animationEnd(row.querySelector('.row-fold')!, 'sb-row-out'); // a fold's: ignored
    expect(done).not.toHaveBeenCalled();
    animationEnd(row, 'sb-row-out');
    expect(done).toHaveBeenCalledTimes(1);
  });

  it('can be cancelled, and then never calls done', () => {
    const { row } = tableRow();
    const done = vi.fn();
    const cancel = playRowLeave(row, true, done);
    cancel();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    expect(done).not.toHaveBeenCalled();
  });

  it('adds no will-change', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/ui/data-table/row-motion.ts'), 'utf8')).not.toContain('will-change');
  });
});
