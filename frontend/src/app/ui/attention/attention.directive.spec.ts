import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ATTENTION_KINDS, AttentionCue, AttentionKind, CUE_LABEL, PERSISTENT_KINDS } from './attention';
import { HALO_MS, SbAttention } from './attention.directive';
import { ATTENTION_STORAGE, AttentionService } from './attention.service';

const cue = (kind: AttentionKind, id: string = kind): AttentionCue => ({ kind, id, chip: CUE_LABEL[kind], announce: null, assertive: false });

@Component({
  imports: [SbAttention],
  template: `
    @for (c of cues(); track $index) { <div class="host" [sbAttention]="c">x</div> }
    <table><tbody><tr [sbAttention]="row()"><td>a</td><td>b</td></tr></tbody></table>
    <div class="outer" [sbAttention]="outer()"><div class="inner" [sbAttention]="inner()">i</div></div>
    <span class="kind-only" sbAttention [kind]="kind()"></span>`,
})
class Host {
  readonly cues = signal<(AttentionCue | null)[]>([]);
  readonly row = signal<AttentionCue | null>(null);
  readonly kind = signal<AttentionKind | null>(null);
  readonly outer = signal<AttentionCue | null>(null);
  readonly inner = signal<AttentionCue | null>(null);
}

class FakeIO {
  static last: FakeIO;
  constructor(private readonly cb: (entries: { isIntersecting: boolean }[]) => void) { FakeIO.last = this; }
  observe(): void {}
  disconnect(): void {}
  emit(isIntersecting: boolean): void { this.cb([{ isIntersecting }]); }
}

let fixture: ComponentFixture<Host>;
const render = (patch: (h: Host) => void) => { patch(fixture.componentInstance); fixture.detectChanges(); };
const el = () => fixture.nativeElement as HTMLElement;
const hosts = () => [...el().querySelectorAll<HTMLElement>('.host')];
const haloing = () => hosts().map((h) => h.classList.contains('att-halo'));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.stubGlobal('IntersectionObserver', undefined);
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: null }] });
  fixture = TestBed.createComponent(Host);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('sbAttention (spec v253 §2.1-2.2)', () => {
  it('gives each kind its class, its resting look and its chip', () => {
    render((h) => h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))));
    const rest: Record<string, string> = { new: 'att-dot', near: 'att-edge', stale: 'att-stale' };
    hosts().forEach((h, i) => {
      const kind = ATTENTION_KINDS[i];
      expect(h.classList.contains('att') && h.classList.contains(`att-${kind}`), kind).toBe(true);
      expect(h.classList.contains(rest[kind] ?? 'att-ring'), kind).toBe(true);
      expect(h.querySelector(':scope > .att-chip')?.textContent, kind).toBe(CUE_LABEL[kind]);
    });
  });

  it('halos persistent kinds only: the first three, never near, stale or a kind-only cue', () => {
    render((h) => { h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))); h.kind.set('gap'); });
    const persistent = ATTENTION_KINDS.map((kind) => PERSISTENT_KINDS.has(kind));
    expect(haloing()).toEqual(persistent.map((p, i) => p && i < 3));
    expect(el().querySelector('.kind-only')!.classList.contains('att-halo')).toBe(false);
  });

  it('never queues near or stale for a halo, even with an id', () => {
    render((h) => h.cues.set([cue('near', 'n1'), cue('stale', 's1')]));
    expect(haloing()).toEqual([false, false]);
    vi.advanceTimersByTime(HALO_MS);
    expect(TestBed.inject(AttentionService).hasHaloed(cue('near', 'n1'))).toBe(false);
  });

  it('ignores an animationend bubbling from a nested host', () => {
    render((h) => { h.outer.set(cue('stop', 'o')); h.inner.set(cue('stop', 'i')); });
    const outer = el().querySelector<HTMLElement>('.outer')!;
    const inner = el().querySelector<HTMLElement>('.inner')!;
    expect([outer.classList.contains('att-halo'), inner.classList.contains('att-halo')]).toEqual([true, true]);
    inner.dispatchEvent(Object.assign(new Event('animationend', { bubbles: true }), { animationName: 'sb-att-halo' }));
    expect([outer.classList.contains('att-halo'), inner.classList.contains('att-halo')]).toEqual([true, false]);
  });

  it('ends a row halo when a cell animation bubbles up', () => {
    render((h) => h.row.set(cue('stop', 'p1')));
    const tr = el().querySelector('tr')!;
    tr.querySelector('td')!.dispatchEvent(Object.assign(new Event('animationend', { bubbles: true }), { animationName: 'sb-att-halo-cell' }));
    expect(tr.classList.contains('att-halo')).toBe(false);
  });

  it('rings a table row and puts the chip in its first cell (Handoff 18)', () => {
    render((h) => h.row.set(cue('stop', 'p1')));
    const tr = el().querySelector('tr')!;
    expect([tr.classList.contains('att-ring'), tr.querySelector('td:first-child > .att-chip')?.textContent]).toEqual([true, 'Stop hit']);
    expect(tr.querySelector(':scope > .att-chip')).toBeNull();
  });

  it('draws a kind-only cue with its chip and no halo, and clears it', () => {
    render((h) => h.kind.set('gap'));
    const span = el().querySelector('.kind-only')!;
    expect([span.className, span.textContent]).toEqual(['kind-only att att-gap att-ring', 'Gapped past stop']);
    render((h) => h.kind.set(null));
    expect([span.className, span.querySelector('.att-chip')]).toEqual(['kind-only', null]);
  });

  it('pulses a halo, rests after HALO_MS or the animation end, and never replays it', () => {
    render((h) => h.cues.set([cue('new', 'a'), cue('stop', 'b')]));
    expect(haloing()).toEqual([true, true]);
    hosts()[1].dispatchEvent(Object.assign(new Event('animationend'), { animationName: 'sb-att-halo' }));
    expect(haloing()).toEqual([true, false]);
    vi.advanceTimersByTime(HALO_MS);
    expect(haloing()).toEqual([false, false]);
    expect(hosts()[0].classList.contains('att-dot')).toBe(true);
    render((h) => h.cues.set([null, null]));
    render((h) => h.cues.set([cue('new', 'a'), cue('stop', 'b')]));
    expect(haloing()).toEqual([false, false]);
    expect(TestBed.inject(AttentionService).hasHaloed(cue('new', 'a'))).toBe(true);
  });

  it('caps at three; a removed host ends clean and frees its slot by priority', () => {
    render((h) => h.cues.set([cue('new', 'a'), cue('new', 'b'), cue('new', 'c'), cue('new', 'd'), cue('stop', 'e')]));
    expect(haloing()).toEqual([true, true, true, false, false]);
    render((h) => h.cues.set([null, cue('new', 'b'), cue('new', 'c'), cue('new', 'd'), cue('stop', 'e')]));
    expect(hosts()[0].className).toBe('host');
    expect(hosts()[0].querySelector('.att-chip')).toBeNull();
    expect(haloing()).toEqual([false, true, true, false, true]);
  });

  it('waits off screen and starts when the row scrolls in', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('stop', 'p1')]));
    FakeIO.last.emit(false);
    expect(haloing()).toEqual([false]);
    FakeIO.last.emit(true);
    expect(haloing()).toEqual([true]);
  });

  it('registers an off-screen row for the count chip and drops it when it scrolls in', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('stop', 'p1')]));
    const svc = TestBed.inject(AttentionService);
    FakeIO.last.emit(false);
    expect(svc.offscreen().get('stop:p1')).toBe(hosts()[0]);
    FakeIO.last.emit(true);
    expect(svc.offscreen().size).toBe(0);
    FakeIO.last.emit(false);
    render((h) => h.cues.set([null]));
    expect(svc.offscreen().size).toBe(0);
  });

  it('announces a cue once, even when it is drawn again', () => {
    const svc = TestBed.inject(AttentionService);
    const spoken: AttentionCue = { ...cue('gap', 'p1'), announce: 'AAPL gapped through stop', assertive: true };
    render((h) => h.cues.set([spoken]));
    render((h) => h.cues.set([null]));
    render((h) => h.cues.set([spoken]));
    expect(svc.assertiveMessage()).toBe('AAPL gapped through stop');
  });
});

@Component({
  imports: [SbAttention],
  template: `<table><tbody><tr [sbAttention]="cue()">@if (cells()) {<td class="lead">›</td><td data-att-chip>AAPL</td>}</tr></tbody></table>`,
})
class ChipCellHost {
  readonly cue = signal<AttentionCue | null>(null);
  readonly cells = signal(false);
}

describe('SbAttention chip cell (V253-14)', () => {
  it('puts a row chip in its [data-att-chip] cell, also when the cells render after the cue', async () => {
    const fixture = TestBed.createComponent(ChipCellHost);
    fixture.componentInstance.cue.set({ kind: 'stop', id: 'p1', chip: 'Stop hit', announce: null, assertive: true });
    fixture.detectChanges();
    fixture.componentInstance.cells.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    const chip = (fixture.nativeElement as HTMLElement).querySelector('.att-chip')!;
    expect(chip.parentElement!.hasAttribute('data-att-chip')).toBe(true);
  });

  it('a cue cleared while the row has no cells leaves no chip when the cells arrive, and drops its observer', async () => {
    const disconnect = vi.spyOn(MutationObserver.prototype, 'disconnect');
    const fixture = TestBed.createComponent(ChipCellHost);
    fixture.componentInstance.cue.set({ kind: 'stop', id: 'p1', chip: 'Stop hit', announce: null, assertive: true });
    fixture.detectChanges();
    fixture.componentInstance.cue.set(null);
    fixture.detectChanges();
    fixture.componentInstance.cells.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).querySelector('.att-chip')).toBeNull();
    expect(disconnect).toHaveBeenCalled();
    disconnect.mockRestore();
  });
});

describe('attention resting styles', () => {
  it('never boxes a trade row or card at rest: the chip carries the cue there', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    expect(motion).not.toMatch(/tr\.att-ring/);
    expect(motion).toContain('.att-ring:not(tr, .compact-row) {');
  });

  it('pulses a table row as one outline: only its end cells draw a side edge', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    const frames = motion.match(/@keyframes sb-att-halo-cell \{.*\}/)![0];
    expect(frames).not.toContain('inset 0 0 0 2px');
    expect(frames).toContain('inset var(--att-left, 0) 0 0');
    expect(motion).toContain('tr.att-halo > td:first-child { --att-left: 2px; }');
    expect(motion).toContain('tr.att-halo > td:last-child { --att-right: -2px; }');
  });
});
