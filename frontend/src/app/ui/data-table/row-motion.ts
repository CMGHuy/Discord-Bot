/**
 * Row insert and remove motion for sb-data-table [rowMotion] (spec v256 §1
 * "List insert" / "List remove", D3; index Handoff 5-7). Plain functions:
 * the table decides which rows move, these touch the DOM. The classes and
 * keyframes live in styles/_motion.scss.
 */
import { playExit } from '../motion/exit';

/** Which shown keys arrived and left between two renders of one table. */
export interface RowMotionDiff {
  /** True only when both renders had rows and shared at least one key. */
  live: boolean;
  entering: ReadonlySet<string>;
  leaving: ReadonlySet<string>;
}

export const EMPTY_ROW_DIFF: RowMotionDiff = Object.freeze({
  live: false,
  entering: new Set<string>(),
  leaving: new Set<string>(),
});

/** A live change moves rows; a first render, an emptied table or a whole new set (page, scope) moves none. */
export function rowMotionDiff(previous: readonly string[], next: readonly string[]): RowMotionDiff {
  if (previous.length === 0 || next.length === 0) return EMPTY_ROW_DIFF;
  const before = new Set(previous);
  if (!next.some((key) => before.has(key))) return EMPTY_ROW_DIFF;
  const after = new Set(next);
  return {
    live: true,
    entering: new Set(next.filter((key) => !before.has(key))),
    leaving: new Set(previous.filter((key) => !after.has(key))),
  };
}

/** `sb-row-tint`'s 600ms in styles/_motion.scss: how long `row-enter` stays. */
export const ROW_ENTER_MS = 600;

const ENTER = 'row-enter';
const LEAVE = 'row-leave';

/** Slide and tint a new row; the class comes off at its own sb-row-tint end or after ROW_ENTER_MS + 100. Returns a cancel. */
export function playRowEnter(el: Element): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  const stop = (): void => {
    if (timer !== null) clearTimeout(timer);
    timer = null;
    el.removeEventListener('animationend', onEnd);
    el.classList.remove(ENTER);
  };
  const onEnd = (event: Event): void => {
    if (event.target === el && (event as AnimationEvent).animationName === 'sb-row-tint') stop();
  };
  el.classList.add(ENTER);
  el.addEventListener('animationend', onEnd);
  timer = setTimeout(stop, ROW_ENTER_MS + 100);
  return stop;
}

/** Wrap each cell's content (or a card's) in the grid fold that sb-row-out collapses. Idempotent. */
export function foldForLeave(el: HTMLElement): void {
  const boxes = el.tagName === 'TR'
    ? [...el.children].filter((child): child is HTMLElement => child instanceof HTMLElement)
    : [el];
  boxes.filter((box) => !box.querySelector(':scope > .row-fold')).forEach(foldBox);
}

function foldBox(box: HTMLElement): void {
  const style = getComputedStyle(box);
  const height = box.clientHeight;
  const pad = wrapper('row-fold-pad');
  pad.style.padding = `${style.paddingTop} ${style.paddingRight} ${style.paddingBottom} ${style.paddingLeft}`;
  pad.append(...box.childNodes);
  const inner = wrapper('row-fold-inner');
  inner.append(pad);
  const fold = wrapper('row-fold');
  fold.append(inner);
  box.append(fold);
  keepPlace(pad, height - pad.offsetHeight, style.verticalAlign);
}

function wrapper(className: string): HTMLDivElement {
  const div = document.createElement('div');
  div.className = className;
  return div;
}

/** Hand the cell's slack (its fixed height minus the content's) to the pad, where the cell's vertical-align put it. */
function keepPlace(pad: HTMLElement, slack: number, align: string): void {
  if (!(slack > 0)) return;
  const above = align === 'middle' ? slack / 2 : align === 'bottom' ? slack : 0;
  pad.style.paddingTop = `${px(pad.style.paddingTop) + above}px`;
  pad.style.paddingBottom = `${px(pad.style.paddingBottom) + slack - above}px`;
}

function px(value: string): number {
  return Number.parseFloat(value) || 0;
}

/** Fold and fade a leaving row, inert, then `done` once; `animate` false removes it at once. Returns a cancel. */
export function playRowLeave(el: HTMLElement, animate: boolean, done: () => void): () => void {
  if (!animate) {
    done();
    return () => undefined;
  }
  el.classList.remove(ENTER);
  foldForLeave(el);
  el.setAttribute('inert', '');
  return playExit(el, LEAVE, true, done);
}
