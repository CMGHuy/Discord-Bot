import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { TradeRow } from '../../api/models';
import { MotionService } from '../motion/motion.service';
import { ATTENTION_KINDS, AttentionCue, AttentionKind, CUE_LABEL, eventCue } from './attention';
import { SbAttention } from './attention.directive';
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
  it('gives each kind its class and its label, and no resting ring, edge or dot class (v277 §2.6)', () => {
    render((h) => h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))));
    hosts().forEach((h, i) => {
      const kind = ATTENTION_KINDS[i];
      expect(h.className, kind).toBe(`host att att-${kind}`);
      expect(h.querySelector(':scope > .att-chip')?.textContent, kind).toBe(CUE_LABEL[kind]);
    });
  });

  it('leads a near-stop or old-price label with the warning glyph, and no other (v277 §2.6, warn gate)', () => {
    render((h) => h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))));
    const glyphs = hosts().map((h) => h.querySelector(':scope > .att-chip > sb-icon.glyph svg') !== null);
    expect(glyphs).toEqual(ATTENTION_KINDS.map((kind) => kind === 'near' || kind === 'stale'));
    const near = hosts()[ATTENTION_KINDS.indexOf('near')].querySelector('.att-chip')!;
    expect([near.firstElementChild!.tagName, near.textContent]).toEqual(['SB-ICON', 'Near stop']);
    render((h) => h.cues.set([]));
    expect(el().querySelectorAll('sb-icon')).toHaveLength(0);
  });

  it('never haloes: no kind, no id and no host carries att-halo, now or later (v277 §2.6)', () => {
    render((h) => { h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))); h.row.set(cue('stop', 'r')); h.kind.set('gap'); });
    const before = hosts().map((h) => h.className);
    vi.advanceTimersByTime(10_000);
    expect(hosts().map((h) => h.className)).toEqual(before);
    expect(el().querySelectorAll('.att-halo')).toHaveLength(0);
  });

  it('draws every cue at once, uncapped; a removed host ends clean', () => {
    render((h) => h.cues.set(['a', 'b', 'c', 'd', 'e'].map((id) => cue('new', id))));
    expect(hosts().map((h) => h.querySelector('.att-chip')?.textContent)).toEqual(Array(5).fill('New'));
    render((h) => h.cues.set([null, ...['b', 'c', 'd', 'e'].map((id) => cue('new', id))]));
    expect([hosts()[0].className, hosts()[0].querySelector('.att-chip')]).toEqual(['host', null]);
  });

  it('counts an unseen event as off screen until its row has been in view once', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('stop', 'p1')]));
    const svc = TestBed.inject(AttentionService);
    FakeIO.last.emit(false);
    expect(svc.offscreen().get('stop:p1')).toBe(hosts()[0]);
    FakeIO.last.emit(true);
    expect([svc.offscreen().size, svc.hasNoticed(cue('stop', 'p1'))]).toEqual([0, true]);
    FakeIO.last.emit(false);
    expect(svc.offscreen().size).toBe(0);
    render((h) => h.cues.set([null]));
    render((h) => h.cues.set([cue('stop', 'p1')]));
    FakeIO.last.emit(false);
    expect(svc.offscreen().size).toBe(0);
  });

  it('a removed host leaves the count, and near, stale and kind-only cues never join it', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('new', 'a')]));
    FakeIO.last.emit(false);
    const svc = TestBed.inject(AttentionService);
    expect(svc.offscreen().size).toBe(1);
    render((h) => { h.cues.set([null, cue('near', 'n1'), cue('stale', 's1')]); h.kind.set('stop'); });
    expect(svc.offscreen().size).toBe(0);
    expect([svc.hasNoticed(cue('near', 'n1')), svc.hasNoticed(cue('stale', 's1'))]).toEqual([false, false]);
  });

  it('without an IntersectionObserver a cue counts as in view at once', () => {
    render((h) => h.cues.set([cue('filled', 'f1')]));
    const svc = TestBed.inject(AttentionService);
    expect([svc.offscreen().size, svc.hasNoticed(cue('filled', 'f1'))]).toEqual([0, true]);
  });

  it("puts a table row's label in its first cell (Handoff 18)", () => {
    render((h) => h.row.set(cue('stop', 'p1')));
    const tr = el().querySelector('tr')!;
    expect([tr.className, tr.querySelector('td:first-child > .att-chip')?.textContent]).toEqual(['att att-stop', 'Stop hit']);
    expect(tr.querySelector(':scope > .att-chip')).toBeNull();
  });

  it('draws a kind-only cue with its label, and clears it', () => {
    render((h) => h.kind.set('gap'));
    const span = el().querySelector('.kind-only')!;
    expect([span.className, span.textContent]).toEqual(['kind-only att att-gap', 'Gapped past stop']);
    render((h) => h.kind.set(null));
    expect([span.className, span.querySelector('.att-chip')]).toEqual(['kind-only', null]);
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

/* v277 Testing: stop, gap, target and fill reach the row and the announcer with motion removed.
 * src/test-setup.ts runs every spec with motion off. */
describe('cues reach the row and the announcer with motion off (v277 §2.6)', () => {
  const trade = (o: Partial<TradeRow>) => ({
    id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
    risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: null, exit_price: null,
    leg_index: 0, leg_total: 1, close_reason: null, ...o,
  }) as TradeRow;

  it('draws stop, gap, target 1 and fill on their hosts, worded, and speaks each, stop and gap assertively', () => {
    expect(TestBed.inject(MotionService).animate()).toBe(false);
    const cues = [
      eventCue(trade({ status: 'CLOSED', close_reason: 'loss', exit_price: 96 })),
      eventCue(trade({ id: 'p2', status: 'CLOSED', close_reason: 'loss', exit_price: 94.4 })),
      eventCue(trade({ id: 'p3', status: 'PARTIAL' })),
      eventCue(trade({ id: 'p4' })),
    ];
    render((h) => h.cues.set(cues));
    expect(hosts().map((h) => [/\batt-(stop|gap|tp1|filled)\b/.exec(h.className)?.[1], h.querySelector('.att-chip')?.textContent]))
      .toEqual([['stop', 'Stop hit'], ['gap', 'Gapped past stop, −1.4R'], ['tp1', 'Target 1 hit'], ['filled', 'Filled']]);
    const svc = TestBed.inject(AttentionService);
    expect(svc.assertiveMessage().split('. ').sort()).toEqual(['AAPL gapped through stop, −1.4R', 'AAPL stop hit, −1.0R']);
    expect(svc.politeMessage().split('. ').sort()).toEqual(['AAPL TP1 hit', 'AAPL entry filled']);
    expect(el().querySelector('.att-halo')).toBeNull();
  });
});

describe('attention resting styles', () => {
  it('pulses a table row as one outline: only its end cells draw a side edge', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8');
    const frames = motion.match(/@keyframes sb-att-halo-cell \{.*\}/)![0];
    expect(frames).not.toContain('inset 0 0 0 2px');
    expect(frames).toContain('inset var(--att-left, 0) 0 0');
    expect(motion).toContain('tr.att-halo > td:first-child { --att-left: 2px; }');
    expect(motion).toContain('tr.att-halo > td:last-child { --att-right: -2px; }');
  });
});
