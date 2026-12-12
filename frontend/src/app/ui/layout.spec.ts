import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ComponentFixture } from '@angular/core/testing';

import { Viewport } from './breakpoints';
import { ControlRow, Drawer, DrawerStepper, Panel, Tab, TabBar, isStepKeyTarget } from './layout';
import { Field } from './field';
import { ViewportService } from './breakpoints';
import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { provideMotion } from './motion/motion.service';
import { OverlayStateService } from './overlay-state';
import { allStyleSources, stripComments } from './testing/all-sources';
import { componentCss, ruleBody } from './testing/component-css';
import { styleRules } from './testing/style-rules';

const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/layout.ts'), 'utf8');
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
/** v252: the four layout components' compiled CSS, in file order, wherever it lives. */
const LAYOUT_CSS = ['sb-panel', 'sb-tab-bar', 'sb-control-row', 'sb-drawer']
  .map((selector) => componentCss('app/ui/layout.ts', selector))
  .join('\n');
/** An absent rule fails here, so no negative below can pass on ''. */
function found(css: string, pattern: RegExp, selector: string): string {
  const match = css.match(pattern)?.[0] ?? '';
  expect(match, selector).not.toBe('');
  return match;
}
const rule = (selector: string) => found(LAYOUT_CSS, new RegExp(`${esc(selector)}\\s*\\{[^}]*\\}`), selector);

/** icon.ts drawings (V241-1, V241-2). sb-icon's `name` leaves no DOM trace. */
const CLOSE_D = 'M6 6l12 12 M18 6 6 18';
const EXPAND_D = 'M9 6l6 6-6 6';
const DOWN_D = 'M6 9l6 6 6-6';

@Component({ imports: [TabBar], template: `<sb-tab-bar [tabs]="tabs" [active]="'plans'" />` })
class TabHost {
  readonly tabs: Tab[] = [
    { id: 'plans', label: 'Plans' }, { id: 'strategies', label: 'Strategies' }, { id: 'tuning', label: 'Tuning' },
  ];
}

function geometry(el: HTMLElement, scrollWidth: number, clientWidth: number, scrollLeft: number) {
  Object.defineProperty(el, 'scrollWidth', { configurable: true, value: scrollWidth });
  Object.defineProperty(el, 'clientWidth', { configurable: true, value: clientWidth });
  Object.defineProperty(el, 'scrollLeft', { configurable: true, value: scrollLeft });
}

describe('sb-tab-bar overflow (v80 D4)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  function mount() {
    const f = TestBed.createComponent(TabHost); f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    return { f, tabs: el.querySelector('.tabs') as HTMLElement, strip: el.querySelector('.strip')! };
  }
  it('scrolls sideways instead of clipping a tab', () => {
    expect(rule('.tabs')).toContain('overflow-x: auto');
    expect(rule('.tab')).toContain('flex: 0 0 auto');
    expect(rule('.tab')).toContain('white-space: nowrap');
  });
  // Merged (v268) from "fades the far edge while more tabs sit off-screen" and "fades the near
  // edge once scrolled to the end".
  it.each([
    { case: 'the far edge while more tabs sit off-screen', scrollLeft: 0, faded: 'fade-end', clear: 'fade-start' },
    { case: 'the near edge once scrolled to the end', scrollLeft: 300, faded: 'fade-start', clear: 'fade-end' },
  ])('fades $case', ({ scrollLeft, faded, clear }) => {
    const { f, tabs, strip } = mount(); geometry(tabs, 600, 300, scrollLeft); tabs.dispatchEvent(new Event('scroll')); f.detectChanges();
    expect(strip.classList).toContain(faded); expect(strip.classList).not.toContain(clear);
  });
  it('shows no fade when every tab fits', () => {
    const { f, tabs, strip } = mount(); geometry(tabs, 300, 300, 0); tabs.dispatchEvent(new Event('scroll')); f.detectChanges();
    expect(strip.classList).not.toContain('fade-start'); expect(strip.classList).not.toContain('fade-end');
  });
  it('sizes tabs from --control-h, so they are 44px on touch', () => expect(rule('.tab')).toContain('min-height: var(--control-h)'));

  it('renders an icon and keeps the label for a tab that opts in, neither for one that does not', () => {
    @Component({
      imports: [TabBar],
      template: `<sb-tab-bar [tabs]="tabs" [active]="'plans'" />`,
    })
    class IconedHost {
      readonly tabs: Tab[] = [
        { id: 'plans', label: 'Plans', icon: 'dashboard' },
        { id: 'strategies', label: 'Strategies' },
      ];
    }
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(IconedHost);
    f.detectChanges();
    const tabs = (f.nativeElement as HTMLElement).querySelectorAll('[role="tab"]');
    expect(tabs[0].querySelector('sb-icon')).not.toBeNull();
    expect(tabs[0].querySelector('.label')?.textContent).toBe('Plans');
    expect(tabs[0].getAttribute('aria-label')).toBe('Plans');
    expect(tabs[1].querySelector('sb-icon')).toBeNull();
    expect(tabs[1].getAttribute('aria-label')).toBeNull();
  });

  it('swaps the label for icon + count on a phone, via CSS', () => {
    // The tab bar's own CSS: sb-panel, earlier in LAYOUT_CSS, has phone blocks too (v252 §2.1).
    const block = componentCss('app/ui/layout.ts', 'sb-tab-bar').match(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/);
    expect(block).not.toBeNull();
    expect(block![1]).toMatch(/\.tab\.iconed \.label \{\s*display: none;/);
    expect(block![1]).toMatch(/\.tab\.iconed \.count \{\s*display: inline;/);
    expect(block![1]).not.toMatch(/sb-icon \{\s*display: none;/);
  });

  it('renders "· N" next to the icon when a count is given, hidden by default', () => {
    @Component({
      imports: [TabBar],
      template: `<sb-tab-bar [tabs]="tabs" [active]="'plans'" />`,
    })
    class CountedHost {
      readonly tabs: Tab[] = [{ id: 'plans', label: 'Plans', icon: 'dashboard', count: 5 }];
    }
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(CountedHost);
    f.detectChanges();
    const tab = (f.nativeElement as HTMLElement).querySelector('[role="tab"]')!;
    expect(tab.querySelector('.count')?.textContent).toBe('· 5');
    expect(rule('.count')).toContain('display: none');
  });
});

describe('sb-panel (v80 D4, v186 D1)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  it('sets its heading as a panel title, not in the field-label style', () => {
    const f = TestBed.createComponent(Panel); f.componentRef.setInput('heading', 'Exposure'); f.detectChanges();
    const h2 = (f.nativeElement as HTMLElement).querySelector('h2')!;
    expect(h2.classList).not.toContain('sb-label'); expect(h2.textContent!.trim()).toBe('Exposure');
  });

  describe('description tooltip', () => {
    function mount(description: string | null) {
      const f = TestBed.createComponent(Panel);
      f.componentRef.setInput('heading', 'Realised P&L');
      f.componentRef.setInput('description', description);
      f.detectChanges();
      return f.nativeElement as HTMLElement;
    }

    it('explains itself through the header hint, not a native title', () => {
      const el = mount('Profit already locked in.');
      expect(el.hasAttribute('title')).toBe(false);
      const hint = el.querySelector('header sb-hint')!;
      expect(hint.querySelector('[role="tooltip"]')!.textContent!.trim()).toBe('Profit already locked in.');
      expect(hint.querySelector('button')!.getAttribute('aria-label')).toBe('About Realised P&L');
    });

    it('adds neither a tooltip nor a hint when it has no description', () => {
      const el = mount(null);
      expect(el.hasAttribute('title')).toBe(false);
      expect(el.querySelector('sb-hint')).toBeNull();
    });

    it('adds no title and no hint when the panel has a hint of its own', () => {
      const f = TestBed.createComponent(Panel);
      f.componentRef.setInput('heading', 'Open positions');
      f.componentRef.setInput('description', 'Every plan by stage.');
      f.componentRef.setInput('descriptionHint', false);
      f.detectChanges();
      const el = f.nativeElement as HTMLElement;
      expect(el.hasAttribute('title')).toBe(false);
      expect(el.querySelector('sb-hint')).toBeNull();
    });
  });
});

describe('sb-control-row and sb-drawer on a phone (v80 D4)', () => {
  it('stacks every control row below 640px', () => {
    expect(LAYOUT_CSS).toMatch(/@media \(max-width: 639px\) \{\s*\.row \{\s*flex-direction: column;\s*align-items: stretch;\s*\}/);
    expect(LAYOUT_CSS).not.toMatch(/\.stacked \{/);
  });
  it('sizes the drawer by the dynamic viewport', () => { expect(rule('.drawer')).toContain('height: 100dvh'); expect(rule('.drawer')).toContain('max-height: 100dvh'); });
  /* v168 §3a: below 640px the drawer is a bottom sheet, a geometry change
   * and not only a keyframe; from 640 to 1023px it takes 85vw from the right. */
  it('becomes a bottom sheet on a phone', () => {
    // Anchored on the .drawer rule: the control row has its own 639px block
    // earlier in the file.
    const phone = componentCss('app/ui/layout.ts', 'sb-drawer').match(/@media \(max-width: 639px\) \{\s*\.drawer \{[\s\S]*?\n\}/);
    expect(phone).not.toBeNull();
    // The block holds two .drawer rules (the sheet geometry, then will-change); ruleBody joins them.
    expect(ruleBody(phone![0], '.drawer'))
      .toBe('margin: auto 0 0; width: 100vw; height: auto; max-height: 85dvh; will-change: transform;');
    expect(ruleBody(phone![0], '.drawer.elev-overlay')).toBe('border-radius: var(--panel-radius) var(--panel-radius) 0 0; border-width: 1px 0 0;');
    expect(ruleBody(phone![0], '.drag-handle')).toMatch(/^display: block;/);
    expect(rule('.drag-handle')).toContain('display: none');
  });
  it('takes 85vw from the right on a tablet', () =>
    expect(LAYOUT_CSS).toMatch(/@media \(min-width: 640px\) and \(max-width: 1023px\) \{\s*\.drawer \{\s*width: 85vw;\s*\}/));
  it('gives the close button a touch-sized target', () => expect(rule('.close')).toContain('min-height: var(--control-h)'));
});

@Component({
  imports: [Panel],
  template: `
    <sb-panel
      [heading]="heading()"
      [inlineFrom]="inlineFrom()"
      [digest]="digest()"
      [problem]="problem()"
      [viewportAt]="viewportAt()"
    >
      <p class="body-content">Body</p>
    </sb-panel>
  `,
})
class CollapseHost {
  readonly heading = signal('Watchlist');
  readonly inlineFrom = signal<Viewport | undefined>(undefined);
  readonly digest = signal<string | null>(null);
  readonly problem = signal<string | null>(null);
  readonly viewportAt = signal<Viewport | null>(null);
}

describe('sb-panel collapse', () => {
  let fixture: ComponentFixture<CollapseHost>;
  let host: CollapseHost;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(CollapseHost);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;

  it('renders in full above its floor', () => {
    host.inlineFrom.set('md'); host.viewportAt.set('md'); fixture.detectChanges();
    expect(el().querySelector('.body')).not.toBeNull();
    expect(el().querySelector('.panel-digest')).toBeNull();
  });

  it('collapses to its digest below its floor', () => {
    host.inlineFrom.set('md'); host.digest.set('no priced symbols yet');
    host.viewportAt.set('sm'); fixture.detectChanges();
    expect(el().querySelector('.panel-digest')!.textContent)
      .toContain('no priced symbols yet');
    expect(el().querySelector('.body')).toBeNull();
  });

  it('expands in place on tap and keeps the digest out of the way', () => {
    host.inlineFrom.set('md'); host.digest.set('3 open');
    host.viewportAt.set('sm'); fixture.detectChanges();
    (el().querySelector('button.panel-toggle') as HTMLElement).click();
    fixture.detectChanges();
    expect(el().querySelector('.body')).not.toBeNull();
    expect(el().querySelector('button.panel-toggle')!.getAttribute('aria-expanded'))
      .toBe('true');
    expect(el().querySelector('.panel-digest')).toBeNull();
  });

  it('draws the expand chevron while collapsed and the down chevron once open (v240 §4)', () => {
    host.inlineFrom.set('md'); host.digest.set('3 open');
    host.viewportAt.set('sm'); fixture.detectChanges();
    const toggle = () => el().querySelector('button.panel-toggle') as HTMLElement;
    const drawn = () => toggle().querySelector(':scope > sb-icon svg path')!.getAttribute('d');

    expect(drawn()).toBe(EXPAND_D);
    expect(toggle().getAttribute('aria-label')).toBe('Expand Watchlist');
    expect(toggle().textContent!.trim()).toBe('');

    toggle().click();
    fixture.detectChanges();
    expect(drawn()).toBe(DOWN_D);
    expect(toggle().getAttribute('aria-label')).toBe('Collapse Watchlist');
    // The name is the button's alone: no tooltip, no second name from the icon.
    expect(toggle().querySelector('sb-icon')!.getAttribute('title')).toBe('');
    expect(toggle().querySelector('sb-icon svg')!.getAttribute('aria-hidden')).toBe('true');
  });

  it('never collapses without a digest — an empty summary is worse than none', () => {
    host.inlineFrom.set('md'); host.digest.set(null);
    host.viewportAt.set('sm'); fixture.detectChanges();
    expect(el().querySelector('.body')).not.toBeNull();
    expect(el().querySelector('button.panel-toggle')).toBeNull();
  });

  it('keeps the title readable while collapsed', () => {
    host.inlineFrom.set('md'); host.digest.set('3 open');
    host.viewportAt.set('sm'); fixture.detectChanges();
    expect(el().textContent).toContain(host.heading());
  });
});

describe('sb-panel force-expand guard', () => {
  let fixture: ComponentFixture<CollapseHost>;
  let host: CollapseHost;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(CollapseHost);
    host = fixture.componentInstance;
    host.inlineFrom.set('md'); host.digest.set('3 open'); host.viewportAt.set('sm');
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;

  it('collapses normally when there is no problem', () => {
    expect(el().querySelector('.body')).toBeNull();
  });

  it('force-expands when the data is stale', () => {
    host.problem.set('stale — last updated 18:41');
    fixture.detectChanges();
    expect(el().querySelector('.body')).not.toBeNull();
  });

  it('says what the problem is rather than just opening', () => {
    host.problem.set('stale — last updated 18:41');
    fixture.detectChanges();
    expect(el().textContent).toContain('stale — last updated 18:41');
  });

  it('offers no collapse toggle while the problem stands', () => {
    // Letting the user re-collapse it would put the warning back behind a
    // digest that does not mention it.
    host.problem.set('failed to load');
    fixture.detectChanges();
    expect(el().querySelector('button.panel-toggle')).toBeNull();
  });
});

/* -- v95 C4 -- tab counts survive icon-only ------------------------------- */

describe('sb-tab-bar narrow widths', () => {
  it('shows the count beside the icon once the label is hidden', () => {
    expect(LAYOUT_CSS).toMatch(/\.tab\.iconed \.label \{\s*display: none;/);
    expect(LAYOUT_CSS).toMatch(/\.tab\.iconed \.count \{\s*display: inline;/);
  });
});

/** One component's compiled styles. */
const stylesOf = (selector: string) => componentCss('app/ui/layout.ts', selector);
const ruleIn = (styles: string, selector: string) =>
  found(styles, new RegExp(`(?:^|\\n)\\s*${esc(selector)}\\s*\\{[^}]*\\}`), selector);
/** sb-panel's own TS text, template included: from its selector to its class. */
const PANEL_SOURCE = SOURCE.slice(SOURCE.indexOf("selector: 'sb-panel'"), SOURCE.indexOf('export class Panel'));

describe('sb-panel header: one height, one baseline (v179 §3.3, §3.4)', () => {
  const PANEL = stylesOf('sb-panel');

  it('aligns label, counts, actions and hint on the text baseline, never their centres', () => {
    const header = ruleIn(PANEL, 'header');
    expect(header).toContain('align-items: baseline');
    expect(header).not.toContain('align-items: center');
    expect(ruleIn(PANEL, '.actions')).toContain('align-items: baseline');
  });

  // Merged (v268) from "gives every header one minimum height and centres its line in it" and
  // "allocates header width to actions even when a toolbar has size containment".
  it.each([
    { case: 'gives every header one minimum height and centres its line in it', selector: 'header', declarations: ['min-height: calc(var(--control-h) + 2 * var(--space-10) + 1px)', 'flex-wrap: wrap', 'align-content: center'] },
    { case: 'allocates header width to actions even when a toolbar has size containment', selector: '.actions', declarations: ['flex: 1 1 auto', 'min-width: 0', 'justify-content: flex-end'] },
  ])('the panel header $case', ({ selector, declarations }) => {
    const rule = ruleIn(PANEL, selector);
    for (const declaration of declarations) expect(rule).toContain(declaration);
  });

  it('keeps one gap between the header and the first row of the body', () => {
    expect(PANEL).toMatch(/:host ::ng-deep \.panel > \.body > :first-child \{\s*margin-top: 0;\s*\}/);
    expect(ruleIn(PANEL, '.body')).toContain('padding: var(--panel-pad)');
  });

  it('wraps long headings within the padded header', () => {
    expect(ruleIn(PANEL, 'h2')).toContain('max-width: 100%');
    expect(ruleIn(PANEL, 'h2')).toContain('overflow-wrap: anywhere');
  });

  /* v195 §1.4: the panel's padding follows row density (14px dense, 20px
   * comfortable on a desktop fine pointer), header and body alike, so the
   * title stays aligned with the content under it. */
  it('pads the header, body, digest and problem rows with the density token', () => {
    expect(ruleIn(PANEL, 'header')).toContain('padding: var(--space-10) var(--panel-pad)');
    expect(ruleIn(PANEL, '.body')).toContain('padding: var(--panel-pad)');
    expect(ruleIn(PANEL, '.panel-digest')).toContain('padding: var(--space-10) var(--panel-pad)');
    expect(ruleIn(PANEL, '.panel-problem')).toContain('padding: var(--space-10) var(--panel-pad)');
    // One declaration is exempt: v252 §2.1's phone bleed is the gutter's own 14px, not a padding.
    const unbled = PANEL.replace('margin-inline: calc(-1 * var(--space-14));', '');
    expect(`${PANEL_SOURCE}\n${unbled}`).not.toContain('var(--space-14)');
  });

  it('puts the hint right beside the title, before the actions (v195 Phase 2)', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(Panel);
    f.componentRef.setInput('heading', 'Exposure');
    f.componentRef.setInput('description', 'What is at risk, by ticker.');
    f.detectChanges();
    const header = (f.nativeElement as HTMLElement).querySelector('header')!;
    expect([...header.children].map((child) => child.tagName.toLowerCase())).toEqual(['h2', 'sb-hint', 'div']);
  });

  it('renders the actions slot inside the header, beside the label', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(Panel);
    f.componentRef.setInput('heading', 'Exposure');
    f.detectChanges();
    const header = (f.nativeElement as HTMLElement).querySelector('header')!;
    expect([...header.children].map((child) => child.tagName.toLowerCase() + '.' + child.className))
      .toEqual(['h2.', 'div.actions']);
  });
});

describe('sb-control-row on the last baseline (v179 §3.4)', () => {
  const ROW = stylesOf('sb-control-row');

  it('aligns controls and plain text on one text line', () => {
    const row = ruleIn(ROW, '.row');
    expect(row).toContain('align-items: last baseline');
    expect(row).not.toContain('flex-end');
  });

  it('still stacks below 640px', () => {
    expect(ROW).toMatch(/@media \(max-width: 639px\) \{\s*\.row \{\s*flex-direction: column;\s*align-items: stretch;\s*\}/);
  });
});


@Component({
  imports: [ControlRow, Field],
  template: `
    <sb-control-row id="plain"><button type="button">Run</button></sb-control-row>
    <sb-control-row id="bar" align="end">
      <sb-field id="arrows" size="auto" [fullRow]="true"><button type="button">‹</button></sb-field>
      <sb-field id="horizon" label="Horizon" size="s"><select><option>Any</option></select></sb-field>
    </sb-control-row>
  `,
})
class RowHost {}

// v246 §A2: field bars opt in; the v179 baseline pin above stays unchanged.
describe('sb-control-row align="end" opt-in (v246 §A2)', () => {
  const ROW = stylesOf('sb-control-row');
  function mount(): HTMLElement {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(RowHost);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }
  it('reflects the alignment on the host: baseline by default, end when asked', () => {
    const el = mount();
    expect(el.querySelector('#plain')!.getAttribute('data-align')).toBe('baseline');
    expect(el.querySelector('#bar')!.getAttribute('data-align')).toBe('end');
  });
  it('aligns an opted-in row along the bottom edge from 640px up', () => {
    expect(ROW).toMatch(
      /@media \(min-width: 640px\) \{\s*:host\(\[data-align=end\]\) \.row \{\s*align-items: flex-end;\s*\}\s*\}/,
    );
  });
  it('keeps last baseline as the default rule', () => {
    expect(ruleIn(ROW, '.row')).toContain('align-items: last baseline');
    expect(ruleIn(ROW, '.row')).not.toContain('flex-end');
  });
  it('holds sb-field wrappers as its direct items', () => {
    const ids = [...mount().querySelectorAll('#bar .row > sb-field')].map((n) => n.id);
    expect(ids).toEqual(['arrows', 'horizon']);
  });
});

@Component({ imports: [TabBar], template: `<sb-tab-bar [tabs]="tabs" [active]="active()" />` })
class ActiveTabHost {
  readonly tabs: Tab[] = [
    { id: 'overview', label: 'Overview' }, { id: 'attribution', label: 'Attribution' },
    { id: 'execution', label: 'Execution' }, { id: 'edge', label: 'Edge' },
    { id: 'pipeline', label: 'Pipeline' }, { id: 'tuning', label: 'Tuning' },
    { id: 'partials', label: 'Partials' },
  ];
  readonly active = signal('overview');
}

/** Every element overflows: 900px of tabs in a 390px phone. Defined on the
 *  prototype so it holds before the first render, which is when the reveal
 *  for a tab chosen by the URL runs. */
function overflowEverything(): () => void {
  Object.defineProperty(HTMLElement.prototype, 'scrollWidth', { configurable: true, get: () => 900 });
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 390 });
  return () => {
    delete (HTMLElement.prototype as unknown as Record<string, unknown>)['scrollWidth'];
    delete (HTMLElement.prototype as unknown as Record<string, unknown>)['clientWidth'];
  };
}

describe('sb-tab-bar keeps the active tab in view (v179 §6b.5)', () => {
  let bounds: ReturnType<typeof vi.spyOn>;
  let extraWidth: number;
  let restore: () => void;
  let resized: ResizeObserverCallback | undefined;
  const observe = vi.fn();
  const disconnect = vi.fn();

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    extraWidth = 0;
    bounds = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      if (this.classList.contains('tabs')) return new DOMRect(0, 0, 390, 44);
      const list = this.closest('.tabs') as HTMLElement | null;
      const index = [...(this.parentElement?.children ?? [])].indexOf(this);
      return new DOMRect(index * (124 + extraWidth) - (list?.scrollLeft ?? 0), 1000, 120 + extraWidth, 44);
    });
    restore = overflowEverything();
    resized = undefined;
    observe.mockClear();
    disconnect.mockClear();
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { resized = callback; }
      observe = observe;
      disconnect = disconnect;
    });
  });

  afterEach(() => {
    restore();
    bounds.mockRestore();
    vi.unstubAllGlobals();
  });

  async function mount(active: string) {
    const f = TestBed.createComponent(ActiveTabHost);
    f.componentInstance.active.set(active);
    f.detectChanges();
    await f.whenStable();
    f.detectChanges();
    return f;
  }

  it('reveals a tab chosen by the URL on first render', async () => {
    const f = await mount('partials');
    expect((f.nativeElement.querySelector('.tabs') as HTMLElement).scrollLeft).toBe(474);
  });

  it('reveals the newly active tab whenever the active tab changes', async () => {
    const f = await mount('overview');
    f.componentInstance.active.set('tuning');
    f.detectChanges();
    await f.whenStable();
    expect((f.nativeElement.querySelector('.tabs') as HTMLElement).scrollLeft).toBe(350);
  });

  it('re-measures the fades after revealing', async () => {
    const f = await mount('overview');
    const strip = (f.nativeElement as HTMLElement).querySelector('.strip')!;
    // scrollLeft 0 on a 900/390 rail: more tabs off to the right only.
    expect(strip.classList).toContain('fade-end');
    expect(strip.classList).not.toContain('fade-start');
  });

  it('reveals again when fonts or viewport changes resize the rail or its tabs', async () => {
    const f = await mount('partials');
    const el = f.nativeElement as HTMLElement;
    expect(observe).toHaveBeenCalledWith(el.querySelector('.tabs'));
    expect(observe).toHaveBeenCalledWith(el.querySelector('.tab.active'));
    extraWidth = 20;
    resized?.([], {} as ResizeObserver);
    expect((el.querySelector('.tabs') as HTMLElement).scrollLeft).toBe(614);
  });

  it('disconnects geometry observation when the tab bar is destroyed', async () => {
    const f = await mount('partials');
    f.destroy();
    expect(disconnect).toHaveBeenCalled();
  });

  it('measures through the shared rail helper, not a private copy', () => {
    expect(SOURCE).toMatch(/import \{ edgeFades, revealActive \} from '\.\/scroll-rail';/);
    expect(SOURCE).toContain('afterRenderEffect(');
  });
});

/* Spec v256 §1 "Tab and segment switch": one underline that slides to the
 * chosen tab. jsdom has no layout, so offsetLeft/offsetWidth are spied: tab i
 * sits at i * (gap + width) inside .tabs. */
describe('sb-tab-bar sliding indicator (v256 §1)', () => {
  let tabWidth: number;
  let resized: ResizeObserverCallback | undefined;
  let spies: { mockRestore(): void }[];

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    tabWidth = 100;
    resized = undefined;
    spies = [
      vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
        return this.getAttribute('role') === 'tab' ? tabWidth : 0;
      }),
      vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) {
        return [...(this.parentElement?.children ?? [])].indexOf(this) * (tabWidth + 4);
      }),
    ];
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { resized = callback; }
      observe() {}
      disconnect() {}
    });
  });

  afterEach(() => {
    spies.forEach((spy) => spy.mockRestore());
    vi.unstubAllGlobals();
  });

  async function mount(active: string) {
    const f = TestBed.createComponent(ActiveTabHost);
    f.componentInstance.active.set(active);
    f.detectChanges();
    await f.whenStable();
    f.detectChanges();
    return f;
  }

  async function choose(f: ComponentFixture<ActiveTabHost>, active: string) {
    f.componentInstance.active.set(active);
    f.detectChanges();
    await f.whenStable();
    f.detectChanges();
  }

  const indicators = (f: ComponentFixture<ActiveTabHost>) => [...(f.nativeElement as HTMLElement).querySelectorAll('.sb-indicator')] as HTMLElement[];

  it('draws exactly one indicator, last inside the scrolling list, hidden from assistive tech', async () => {
    const f = await mount('overview');
    const [bar, ...rest] = indicators(f);
    expect(rest).toEqual([]);
    expect(bar.classList).toContain('tab-indicator');
    expect(bar.parentElement!.classList).toContain('tabs');
    expect(bar.parentElement!.lastElementChild).toBe(bar);
    expect(bar.getAttribute('aria-hidden')).toBe('true');
  });

  it('lays it under the active tab on first render without sliding there', async () => {
    const f = await mount('execution');
    const [bar] = indicators(f);
    expect(bar.style.transform).toBe('translateX(208px) scaleX(100)');
    expect(bar.classList).not.toContain('ready');
    expect(bar.style.visibility).toBe('');
  });

  it('slides to a newly chosen tab, still one element', async () => {
    const f = await mount('overview');
    await choose(f, 'edge');
    expect(indicators(f)).toHaveLength(1);
    const [bar] = indicators(f);
    expect(bar.style.transform).toBe('translateX(312px) scaleX(100)');
    expect(bar.classList).toContain('ready');
  });

  it('re-measures when the tabs resize (late fonts, the phone icon-only form)', async () => {
    const f = await mount('attribution');
    tabWidth = 120;
    resized?.([], {} as ResizeObserver);
    f.detectChanges();
    expect(indicators(f)[0].style.transform).toBe('translateX(124px) scaleX(120)');
  });

  it('jumps, never slides in from the left, when a tab is chosen after none', async () => {
    const f = await mount('overview');
    await choose(f, 'edge');
    await choose(f, 'nowhere');
    await choose(f, 'execution');
    const [bar] = indicators(f);
    expect(bar.style.transform).toBe('translateX(208px) scaleX(100)');
    expect(bar.classList).not.toContain('ready');
  });

  it('stays hidden while there is nothing to measure', async () => {
    tabWidth = 0;
    const f = await mount('overview');
    const [bar] = indicators(f);
    expect(bar.style.visibility).toBe('hidden');
    expect(bar.style.transform).toBe('');
  });

  it('draws the underline with the indicator, not with a border on the active tab', () => {
    const css = componentCss('app/ui/layout.ts', 'sb-tab-bar');
    expect(ruleBody(css, '.tab-indicator')).toBe('bottom: 0; height: 2px; background: var(--accent);');
    expect(ruleBody(css, '.tabs')).toContain('position: relative;');
    expect(ruleBody(css, '.active')).toBe('color: var(--text);');
    // The transparent 2px border stays, so a tab's height does not change.
    expect(ruleBody(css, '.tab')).toContain('border-bottom: 2px solid transparent;');
    expect(ruleBody(css, '.tab')).not.toContain('border-color');
  });
});

/** The Drawer component's own styles: `rule('header')` alone would match
 *  sb-panel's header, which comes first in LAYOUT_CSS. First match wins, so
 *  the phone block's later .drawer rules stay out. */
const DRAWER_CSS = '\n' + componentCss('app/ui/layout.ts', 'sb-drawer');
const drawerRule = (selector: string) =>
  found(DRAWER_CSS, new RegExp(`\\n\\s*${esc(selector)}\\s*\\{[^}]*\\}`), selector);

@Component({
  imports: [Drawer],
  template: `
    <sb-drawer [open]="true" heading="AAPL">
      <span drawer-header class="mark">Paper trade</span>
      <p class="content">Body</p>
    </sb-drawer>
  `,
})
class DrawerSlotHost {}

describe('sb-drawer header slot (v179 §3.2)', () => {
  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
  });

  it('projects [drawer-header] content into the header, after the heading', () => {
    const fixture = TestBed.createComponent(DrawerSlotHost);
    fixture.detectChanges();
    const header = (fixture.nativeElement as HTMLElement).querySelector('sb-drawer header')!;
    const children = [...header.children].map((child) => child.tagName.toLowerCase() + (child.className ? `.${child.className}` : ''));
    expect(children[0]).toBe('h2');
    expect(header.querySelector('.mark')?.textContent).toBe('Paper trade');
    expect(header.querySelector('.mark')?.previousElementSibling?.tagName).toBe('H2');
    const body = (fixture.nativeElement as HTMLElement).querySelector('sb-drawer .body')!;
    expect(body.querySelector('.content')).not.toBeNull();
    expect(body.querySelector('.mark')).toBeNull();
  });

  it('keeps heading, marker and close on one baseline with the close pushed to the end', () => {
    const header = drawerRule('header');
    expect(header).toContain('align-items: baseline');
    expect(header).toContain('flex-wrap: wrap');
    expect(header).not.toContain('align-items: center');
    expect(header).not.toContain('justify-content: space-between');
    expect(drawerRule('.close')).toContain('margin-left: auto');
  });
});

describe('sb-drawer close draws the close icon (v240 §4)', () => {
  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
  });

  it('is the close icon in a button named Close, with no text', () => {
    const fixture = TestBed.createComponent(DrawerSlotHost);
    fixture.detectChanges();
    const close = (fixture.nativeElement as HTMLElement).querySelector('sb-drawer header button.close')!;
    expect(close.getAttribute('aria-label')).toBe('Close');
    expect(close.textContent!.trim()).toBe('');
    const icon = close.querySelector(':scope > sb-icon')!;
    expect(icon.querySelector('svg path')!.getAttribute('d')).toBe(CLOSE_D);
    expect(icon.getAttribute('title')).toBe('');
    expect(icon.querySelector('svg')!.getAttribute('aria-hidden')).toBe('true');
    expect(close.querySelectorAll('[aria-label]')).toHaveLength(0);
  });

  it('keeps its touch target and drops the glyph font size', () => {
    const close = drawerRule('.close');
    expect(close).toContain('min-width: var(--control-h)');
    expect(close).toContain('min-height: var(--control-h)');
    expect(close).not.toContain('font-size');
  });
});

describe('sb-drawer scrolls its body, not the dialog', () => {
  // A long day on the Calendar could not be scrolled on a phone: .body grew to
  // its content, the dialog scrolled instead, and the sheet's
  // `overscroll-behavior: contain` on .body (never overflowing) swallowed the scroll.
  it('is a column that never scrolls itself while open, and a closed one stays hidden', () => {
    const open = drawerRule('.drawer[open]');
    expect(open).toContain('display: flex');
    expect(open).toContain('flex-direction: column');
    expect(open).toContain('overflow: hidden');
    expect(drawerRule('.drawer')).not.toContain('display:');
  });

  it('gives .body a bounded height so it is the scroller, and keeps the header and handle fixed', () => {
    const body = drawerRule('.body');
    expect(body).toContain('flex: 1 1 auto');
    expect(body).toContain('min-height: 0');
    expect(body).toContain('overflow-y: auto');
    expect(drawerRule('header')).toContain('flex: none');
    expect(drawerRule('.drag-handle')).toContain('flex: none');
  });
});

describe('sb-drawer swipe down to close (phone sheet)', () => {
  function setup(phone: boolean) {
    installDialogPolyfill();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideMotion(false),
        { provide: ViewportService, useValue: { isPhone: () => phone } },
      ],
    });
    const fixture = TestBed.createComponent(DrawerSlotHost);
    fixture.detectChanges();
    const dialog = (fixture.nativeElement as HTMLElement).querySelector('dialog')!;
    return { fixture, dialog, body: dialog.querySelector<HTMLElement>('.body')! };
  }
  const touch = (type: string, y: number, target: Element) => {
    const event = new Event(type, { bubbles: true });
    Object.defineProperty(event, 'touches', { value: type === 'touchend' ? [] : [{ clientY: y }] });
    target.dispatchEvent(event);
  };

  it('closes when the sheet is pulled down past the threshold', () => {
    const { dialog, body } = setup(true);
    touch('touchstart', 100, body); touch('touchmove', 140, body);
    expect(dialog.style.transform).toBe('translateY(40px)');
    touch('touchmove', 220, body); touch('touchend', 220, body);
    expect(dialog.open).toBe(false);
  });

  // Merged (v268) from "eases back and stays open on a short pull" and "does nothing off the
  // phone (tablet and desktop drawers slide from the right)".
  it.each([
    { case: 'eases back and stays open on a short pull', phone: true, pull: 130 },
    { case: 'does nothing off the phone (tablet and desktop drawers slide from the right)', phone: false, pull: 300 },
  ])('the drawer $case', ({ phone, pull }) => {
    const { dialog, body } = setup(phone);
    touch('touchstart', 100, body); touch('touchmove', pull, body); touch('touchend', pull, body);
    expect(dialog.open).toBe(true);
    expect(dialog.style.transform).toBe('');
  });

  it('never closes while the body is scrolled down: that drag is reading', () => {
    const { dialog, body } = setup(true);
    body.scrollTop = 50;
    touch('touchstart', 100, body); touch('touchmove', 300, body); touch('touchend', 300, body);
    expect(dialog.open).toBe(true);
  });

  it('flags the sheet drag for the toast host while the finger pulls', () => {
    const { body } = setup(true);
    const state = TestBed.inject(OverlayStateService);
    touch('touchstart', 100, body); touch('touchmove', 130, body);
    expect(state.sheetDragging()).toBe(true);
    touch('touchend', 130, body);
    expect(state.sheetDragging()).toBe(false);
  });

  it('drops the flag when the sheet is destroyed mid-drag', () => {
    const { fixture, body } = setup(true);
    const state = TestBed.inject(OverlayStateService);
    touch('touchstart', 100, body); touch('touchmove', 130, body);
    expect(state.sheetDragging()).toBe(true);
    fixture.destroy();
    expect(state.sheetDragging()).toBe(false);
  });

  it('drops the flag when the drag turns into reading the body', () => {
    const { body } = setup(true);
    const state = TestBed.inject(OverlayStateService);
    touch('touchstart', 100, body); touch('touchmove', 130, body);
    expect(state.sheetDragging()).toBe(true);
    body.scrollTop = 50;
    touch('touchmove', 150, body);
    expect(state.sheetDragging()).toBe(false);
  });

  it('never flags a drag off the phone', () => {
    const { body } = setup(false);
    touch('touchstart', 100, body); touch('touchmove', 300, body);
    expect(TestBed.inject(OverlayStateService).sheetDragging()).toBe(false);
  });
});

/** v186 D1, v195 Phase 2: the one panel title, 13px -- the same list is pinned in panel-header.spec.ts. */
const PANEL_TITLE = [
  'font-family: var(--font-sans);',
  'font-weight: 600;',
  'font-size: var(--text-table);',
  'color: var(--text);',
  'letter-spacing: normal;',
];

describe('sb-panel title and conditional header rule (v186 D1, D2)', () => {
  const PANEL = stylesOf('sb-panel');
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function mount(inputs: Record<string, unknown>) {
    const f = TestBed.createComponent(Panel);
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    return { header: el.querySelector('header'), body: el.querySelector('.body')! };
  }

  it('sets the title in the UI face, 600, at the 13px table step, as the text was given', () => {
    const h2 = ruleIn(PANEL, 'h2');
    for (const declaration of PANEL_TITLE) expect(h2, declaration).toContain(declaration);
    expect(h2).not.toContain('text-transform');
    expect(PANEL_SOURCE).toContain('<h2');
    expect(PANEL_SOURCE).not.toContain('<h2 class=');
    expect(h2).not.toContain('--text-body');
  });

  it('keeps the ruled class on flush and divided headers; the divider itself is on every header (v252 §2.1)', () => {
    const header = ruleIn(PANEL, 'header');
    expect(header).toContain('min-height: calc(var(--control-h) + 2 * var(--space-10) + 1px)');
  });

  it('rules the header of a flush panel', () => {
    const { header, body } = mount({ heading: 'Open positions', flush: true });
    expect(header!.classList).toContain('ruled');
    expect(body.classList).toContain('flush');
    expect(body.classList).not.toContain('tight');
  });

  it('rules the header of a divided panel and keeps its body padding', () => {
    const { header, body } = mount({ heading: 'Market movers', divided: true });
    expect(header!.classList).toContain('ruled');
    expect(body.classList).not.toContain('flush');
    expect(body.classList).not.toContain('tight');
  });

  it('leaves a plain headed panel unruled and tightens its first gap', () => {
    const { header, body } = mount({ heading: 'Exposure' });
    expect(header!.classList).not.toContain('ruled');
    expect(body.classList).toContain('tight');
    expect(ruleIn(PANEL, '.body.tight')).toContain('padding-top: var(--space-12)');
  });

  it('keeps the full body padding on a panel with no heading', () => {
    const { header, body } = mount({});
    expect(header).toBeNull();
    expect(body.classList).not.toContain('tight');
    expect(ruleIn(PANEL, '.body')).toContain('padding: var(--panel-pad)');
  });

  it('draws the collapse toggle in a readable colour, not the rule colour', () => {
    const toggle = ruleIn(PANEL, '.panel-toggle');
    expect(toggle).toContain('color: var(--text-muted);');
    expect(toggle).not.toContain('--text-faint');
  });
});

/** v186 D2: the non-flush headed panels whose body opens with a tab strip or a table. */
describe('panels whose body opens with a tab strip or a table are divided (v186 D2)', () => {
  const DIVIDED: [string, string][] = [
    ['src/app/workspaces/calendar/calendar.ts', 'By weekday (all history)'],
    ['src/app/workspaces/reports/attribution-tab.ts', 'Factors'],
    ['src/app/workspaces/reports/attribution-tab.ts', 'Direction and horizon splits'],
    ['src/app/workspaces/calendar/day/calendar-day.ts', 'What drove it'],
    ['src/app/workspaces/dashboard/panels/market-movers.ts', 'Market movers'],
    ['src/app/workspaces/gallery/gallery.ts', 'sb-tab-bar -- scrolls with an edge fade when the tabs do not fit'],
  ];
  for (const [path, heading] of DIVIDED) {
    it(`${path}: "${heading}"`, () => {
      const source = readFileSync(join(process.cwd(), path), 'utf8');
      const tag = source.match(new RegExp(`<sb-panel[^>]*? heading="${esc(heading)}"[^>]*>`))?.[0] ?? '';
      expect(tag, `no <sb-panel heading="${heading}"> in ${path}`).not.toBe('');
      expect(tag).toContain('[divided]="true"');
    });
  }
});

/* v252 §2.1: Sass's expanded output closes each top-level @media at column 0.
 * Comments go first: shell's says "@media", which would start a false match. */
const MEDIA_RE = /@media ([^{]+) \{([\s\S]*?)\n\}/g;
const mediaIn = (css: string, query: string) =>
  [...stripComments(css).matchAll(MEDIA_RE)].filter((m) => m[1] === query).map((m) => m[2]).join('\n');
const outsideMedia = (css: string) => stripComments(css).replace(MEDIA_RE, '');
const flat = (css: string) => css.replace(/\s+/g, ' ');

describe('v252 §2.1: panel chrome — header divider, nested corners, phone panels edge to edge', () => {
  const PANEL_CSS = componentCss('app/ui/layout.ts', 'sb-panel');
  const BASE = outsideMedia(PANEL_CSS);
  const PHONE = mediaIn(PANEL_CSS, '(max-width: 639px)');
  const HEADER_CSS = componentCss('app/ui/panel-header.ts');

  it('draws the 1px divider under every sb-panel header, ruled or not', () => {
    expect(ruleBody(BASE, 'header')).toContain('border-bottom: 1px solid var(--border);');
    expect(ruleBody(BASE, 'header')).not.toContain('transparent');
    expect(ruleBody(PANEL_CSS, 'header.ruled')).toBe('');
  });

  it('keeps one header height and padding, so two panels side by side still line up', () => {
    expect(ruleBody(BASE, 'header')).toContain('min-height: calc(var(--control-h) + 2 * var(--space-10) + 1px);');
    expect(ruleBody(BASE, 'header')).toContain('padding: var(--space-10) var(--panel-pad);');
  });

  it('starts a headed body 12px under the divider, 8px on phone', () => {
    expect(ruleBody(BASE, '.body.tight')).toBe('padding-top: var(--space-12);');
    expect(ruleBody(PHONE, '.body.tight')).toBe('padding-top: var(--space-8);');
  });

  it('rules every sb-panel-header and leaves 12px under it, 8px on phone (it adds 13px, 9px on phone)', () => {
    const header = ruleBody(outsideMedia(HEADER_CSS), 'header');
    expect(header).toContain('border-bottom: 1px solid var(--border);');
    expect(header).toContain('margin-bottom: var(--space-12);');
    expect(ruleBody(mediaIn(HEADER_CSS, '(max-width: 639px)'), 'header')).toBe('margin-bottom: var(--space-8);');
  });

  it('runs a phone panel edge to edge over the workspace gutter, rounding only its top corners', () => {
    expect(ruleBody(PHONE, ':host')).toBe('display: block; margin-inline: calc(-1 * var(--space-14));');
    expect(ruleBody(PHONE, '.panel')).toBe('border-inline-width: 0; border-radius: var(--panel-radius) var(--panel-radius) 0 0;');
  });

  it('bleeds exactly the gutter the shell gives a phone workspace', () => {
    const shell = componentCss('app/shell/shell.ts');
    expect(ruleBody(mediaIn(shell, '(max-width: 1439px)'), '.workspace')).toBe('padding: var(--space-14);');
    expect(ruleBody(mediaIn(shell, '(max-width: 639px)'), '.workspace')).toBe('');
  });

  it('keeps a 12px gutter in a flush phone body, so table text and focus rings clear the screen edge', () => {
    expect(ruleBody(PHONE, '.flush')).toBe('padding-inline: var(--space-12);');
  });

  it('rounds a nested panel 8px on all four corners and leaves a drawer\'s panels as they were', () => {
    const phone = flat(PHONE);
    expect(phone).toContain(':host-context(.panel) { margin-inline: 0; }');
    expect(phone).toContain(':host-context(.panel) .panel { border-inline-width: 1px; border-radius: var(--panel-inner-radius); }');
    expect(phone).toContain(':host-context(.drawer) { margin-inline: 0; }');
    expect(phone).toContain(':host-context(.drawer) .panel { border-inline-width: 1px; border-radius: var(--panel-radius); }');
    expect(phone.indexOf(':host-context(.panel) .panel')).toBeGreaterThan(phone.indexOf(':host-context(.drawer) .panel'));
  });

  it('leaves every sticky element on its current offset; sb-panel\'s header is not one of them', () => {
    const OFFSET_RE = /(?:^|;)\s*(top|left|bottom):\s*([^;]+)/;
    const sticky = allStyleSources().flatMap(({ name, source }) =>
      styleRules(name, source)
        .filter((rule) => /position:\s*sticky/.test(rule.body))
        .map((rule) => {
          const offset = OFFSET_RE.exec(rule.body);
          return `${name.replace(/\.component\.scss$/, '')} ${offset ? `${offset[1]}=${offset[2].trim()}` : 'none'}`;
        }));
    expect([...new Set(sticky)].sort()).toEqual([
      'app/shell/shell top=0',
      'app/shell/shell top=var(--topbar-h)',
      'app/ui/data-table/data-table left=0',
      'app/ui/data-table/data-table top=0',
      'app/ui/matrix left=0',
      'app/ui/split-host top=var(--topbar-h)',
      'app/workspaces/analytics/tabs/runner-endings left=0',
      'app/workspaces/guide/guide top=var(--space-14)',
      'app/workspaces/system/settings-tab bottom=0',
    ]);
  });
});

describe('isStepKeyTarget on a menu (v254 final review)', () => {
  it('leaves arrows to a focused menu item', () => {
    const item = document.createElement('button');
    item.setAttribute('role', 'menuitem');
    expect(isStepKeyTarget(item)).toBe(true);
  });
});

describe('isStepKeyTarget (spec v254 §1.2, index Handoff 12)', () => {
  let root: HTMLElement;
  const make = (html: string) => {
    root = document.createElement('dialog');
    root.innerHTML = html;
    document.body.append(root);
    return (selector: string) => root.querySelector(selector)!;
  };
  afterEach(() => root?.remove());

  it('is false for nothing, the document and plain content', () => {
    const at = make('<p class="p">Body</p>');
    expect([isStepKeyTarget(null), isStepKeyTarget(document), isStepKeyTarget(at('.p'))]).toEqual([false, false, false]);
  });

  it('is true for fields, editables and arrow-owning widgets, inner nodes included', () => {
    const at = make(`
      <input class="field" /><textarea class="area"></textarea><select class="pick"><option>1</option></select>
      <div class="editable" contenteditable="true"><b class="inner">x</b></div>
      <div role="tablist"><button role="tab" class="tab">A</button></div>
      <div role="slider" class="slider" tabindex="0"></div>
      <div role="radio" class="radio"></div><div role="option" class="option"></div>
      <div role="gridcell" class="gridcell"></div><div role="separator" class="separator"></div>`);
    for (const selector of [
      '.field', '.area', '.pick', '.editable', '.inner', '.tab', '.slider', '.radio', '.option', '.gridcell', '.separator',
    ]) {
      expect(isStepKeyTarget(at(selector)), selector).toBe(true);
    }
  });

  it('is false inside a contenteditable="false" island', () => {
    const at = make('<div contenteditable="false"><span class="s">x</span></div>');
    expect(isStepKeyTarget(at('.s'))).toBe(false);
  });

  it('is true inside a sideways scroller that overflows, false when it fits', () => {
    const at = make('<div class="scroller" style="overflow-x: auto"><span class="cell">wide</span></div>');
    const scroller = at('.scroller');
    Object.defineProperty(scroller, 'clientWidth', { configurable: true, value: 300 });
    Object.defineProperty(scroller, 'scrollWidth', { configurable: true, value: 900 });
    expect(isStepKeyTarget(at('.cell'))).toBe(true);
    Object.defineProperty(scroller, 'scrollWidth', { configurable: true, value: 300 });
    expect(isStepKeyTarget(at('.cell'))).toBe(false);
  });

  it('counts an overflow-x: scroll element that overflows too', () => {
    const at = make('<div class="scroller" style="overflow-x: scroll"><span class="cell">wide</span></div>');
    Object.defineProperty(at('.scroller'), 'clientWidth', { value: 300 });
    Object.defineProperty(at('.scroller'), 'scrollWidth', { value: 900 });
    expect(isStepKeyTarget(at('.cell'))).toBe(true);
  });

  it('stops at the dialog: a scroller outside it does not count', () => {
    const outer = document.createElement('div');
    outer.style.overflowX = 'auto';
    Object.defineProperty(outer, 'clientWidth', { value: 300 });
    Object.defineProperty(outer, 'scrollWidth', { value: 900 });
    const at = make('<p class="p">Body</p>');
    outer.append(root);
    document.body.append(outer);
    expect(isStepKeyTarget(at('.p'))).toBe(false);
    outer.remove();
  });
});

describe('sb-drawer overlay shape (v254 §3)', () => {
  const DRAWER = componentCss('app/ui/layout.ts', 'sb-drawer');
  /** A top-level rule's body (column 0 in Sass's expanded output), never one nested in @media. */
  const topLevel = (selector: string) => {
    const esc = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return DRAWER.match(new RegExp(`^${esc} \\{([^}]*)\\}`, 'm'))?.[1].replace(/\s+/g, ' ').trim() ?? '';
  };

  it('rounds the side drawer on its open (left) edge only, from 640px', () => {
    expect(topLevel('.drawer.elev-overlay')).toBe(
      'border-radius: var(--panel-radius) 0 0 var(--panel-radius); border-width: 0 0 0 1px;',
    );
  });

  it('keeps the phone sheet rounded on its open (top) edge', () => {
    expect(DRAWER.replace(/\s+/g, ' ')).toContain(
      '.drawer.elev-overlay { border-radius: var(--panel-radius) var(--panel-radius) 0 0; border-width: 1px 0 0; }',
    );
  });
});

@Component({
  imports: [Drawer],
  template: `
    <sb-drawer [open]="true" heading="AAPL" [stepper]="stepper()" (prev)="onPrev()" (next)="onNext()">
      <span drawer-header class="mark">Paper trade</span>
      <input class="field" />
      <p class="content">Body</p>
    </sb-drawer>
  `,
})
class StepperHost {
  readonly stepper = signal<DrawerStepper | null>({ hasPrev: true, hasNext: true });
  prevs = 0;
  nexts = 0;
  onPrev(): void { this.prevs += 1; }
  onNext(): void { this.nexts += 1; }
}

describe('sb-drawer stepper (spec v254 §1.1)', () => {
  let fixture: ComponentFixture<StepperHost>;
  const q = <T extends Element>(selector: string) => (fixture.nativeElement as HTMLElement).querySelector<T>(selector);
  const key = (selector: string, k: string, init: KeyboardEventInit = {}) => {
    const event = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init });
    q(selector)!.dispatchEvent(event);
    return event;
  };
  const counts = () => [fixture.componentInstance.prevs, fixture.componentInstance.nexts];

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    fixture = TestBed.createComponent(StepperHost);
    fixture.detectChanges();
  });

  it('draws ‹ › between the header slot and Close, named Previous and Next', () => {
    const header = q('sb-drawer header')!;
    const order = [...header.children].map((child) => child.className.split(' ')[0] || child.tagName.toLowerCase());
    expect(order).toEqual(['h2', 'mark', 'stepper', 'close']);
    expect(q('button.step-prev')!.getAttribute('aria-label')).toBe('Previous');
    expect(q('button.step-next')!.getAttribute('aria-label')).toBe('Next');
    expect(q('button.step-prev')!.getAttribute('type')).toBe('button');
    expect(q('button.step-prev sb-icon')).not.toBeNull();
  });

  it('emits prev and next on click and disables a missing direction', () => {
    q<HTMLButtonElement>('button.step-prev')!.click();
    q<HTMLButtonElement>('button.step-next')!.click();
    expect(counts()).toEqual([1, 1]);
    fixture.componentInstance.stepper.set({ hasPrev: false, hasNext: true });
    fixture.detectChanges();
    expect(q<HTMLButtonElement>('button.step-prev')!.disabled).toBe(true);
    expect(q<HTMLButtonElement>('button.step-next')!.disabled).toBe(false);
  });

  it('renders no stepper and steps nothing without the input', () => {
    fixture.componentInstance.stepper.set(null);
    fixture.detectChanges();
    expect(q('sb-drawer .stepper')).toBeNull();
    expect(key('.content', 'ArrowRight').defaultPrevented).toBe(false);
    expect(counts()).toEqual([0, 0]);
  });

  it('steps on ← and → from the drawer body and owns the key', () => {
    expect(key('.content', 'ArrowLeft').defaultPrevented).toBe(true);
    expect(key('.content', 'ArrowRight').defaultPrevented).toBe(true);
    expect(counts()).toEqual([1, 1]);
  });

  it('leaves the key alone at an end, with a modifier held, or for other keys', () => {
    fixture.componentInstance.stepper.set({ hasPrev: false, hasNext: true });
    fixture.detectChanges();
    expect(key('.content', 'ArrowLeft').defaultPrevented).toBe(false);
    for (const mod of ['altKey', 'ctrlKey', 'metaKey', 'shiftKey']) key('.content', 'ArrowRight', { [mod]: true });
    key('.content', 'ArrowDown');
    expect(counts()).toEqual([0, 0]);
  });

  it.each([
    ['step-next', 'step-prev', { hasPrev: true, hasNext: false }, 'ArrowLeft', [1, 1]],
    ['step-prev', 'step-next', { hasPrev: false, hasNext: true }, 'ArrowRight', [1, 1]],
  ] as const)('moves focus off %s when it reaches its end, so the opposite arrow still steps', (used, other, end, arrow, expected) => {
    const button = q<HTMLButtonElement>(`button.${used}`)!;
    button.focus();
    button.click();
    fixture.componentInstance.stepper.set(end);
    fixture.detectChanges();
    expect(document.activeElement).toBe(q(`button.${other}`));
    document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: arrow, bubbles: true, cancelable: true }));
    expect(counts()).toEqual(expected);
  });

  it('falls back to Close when both directions run out under the focused button', () => {
    q<HTMLButtonElement>('button.step-next')!.focus();
    fixture.componentInstance.stepper.set({ hasPrev: false, hasNext: false });
    fixture.detectChanges();
    expect(document.activeElement).toBe(q('sb-drawer button.close'));
  });

  it('leaves focus where it is when the focused element is not a disabled step', () => {
    q<HTMLInputElement>('.field')!.focus();
    fixture.componentInstance.stepper.set({ hasPrev: false, hasNext: false });
    fixture.detectChanges();
    expect(document.activeElement).toBe(q('.field'));
  });

  it('ignores arrow keys from a form field (isStepKeyTarget)', () => {
    expect(key('.field', 'ArrowLeft').defaultPrevented).toBe(false);
    expect(key('.field', 'ArrowRight').defaultPrevented).toBe(false);
    expect(counts()).toEqual([0, 0]);
  });
});

describe('sb-drawer stepper and grab handle styles (spec v254 §1.1, Tests)', () => {
  const css = () => componentCss('app/ui/layout.ts', 'sb-drawer').replace(/\s+/g, ' ');

  it('sizes ‹ › like Close: 44px on touch through --control-h', () => {
    expect(css()).toMatch(/\.step \{[^}]*min-width: var\(--control-h\);[^}]*min-height: var\(--control-h\)/);
    expect(css()).toMatch(/\.stepper \{[^}]*margin-left: auto/);
    expect(css()).toMatch(/\.stepper ~ \.close \{[^}]*margin-left: 0/);
  });

  it('gives the phone sheet a 44px grab area around the 4px handle', () => {
    expect(css()).toMatch(/\.grab \{[^}]*display: none/);
    const phone = css().split('@media (max-width: 639px)').slice(1).join(' ');
    expect(phone).toMatch(/\.grab \{[^}]*display: flex;[^}]*min-height: var\(--hit-min\)/);
  });

  it('keeps the handle inside the grab area', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    const fixture = TestBed.createComponent(DrawerSlotHost);
    fixture.detectChanges();
    const grab = (fixture.nativeElement as HTMLElement).querySelector('sb-drawer .grab')!;
    expect(grab.getAttribute('aria-hidden')).toBe('true');
    expect(grab.querySelector(':scope > .drag-handle')).not.toBeNull();
  });
});
