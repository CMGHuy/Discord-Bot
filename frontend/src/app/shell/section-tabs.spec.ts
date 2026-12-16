import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Component, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { allSources } from '../ui/testing/all-sources';
import { componentCss, ruleBody } from '../ui/testing/component-css';
import { NAV_ENTRIES, NavEntry, NavSection } from './nav';
import { SectionTabs } from './section-tabs';

@Component({ template: '' })
class Blank {}

const SOURCE = readFileSync(join(process.cwd(), 'src/app/shell/section-tabs.ts'), 'utf8');
const SOURCE_CSS = componentCss('app/shell/section-tabs.ts');
const entry = (path: string) => NAV_ENTRIES.find((candidate) => candidate.path === path)!;
const section = (path: string) => NAV_ENTRIES.flatMap((e) => e.sections ?? []).find((s) => s.path === path)!;

describe('SectionTabs (sb-section-tabs, v202 §1)', () => {
  let fixture: ComponentFixture<SectionTabs>;
  const el = () => fixture.nativeElement as HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([{ path: '**', component: Blank }])],
    });
    fixture = TestBed.createComponent(SectionTabs);
  });

  function render(navEntry: NavEntry | null, active: NavSection | null): void {
    fixture.componentRef.setInput('entry', navEntry);
    fixture.componentRef.setInput('active', active);
    fixture.detectChanges();
  }

  const tabs = () => [...el().querySelectorAll('a.segment')].map((a) => [a.textContent!.trim(), a.getAttribute('href')]);

  it('renders nothing off the nav and on a single page', () => {
    render(null, null);
    expect(el().querySelector('nav')).toBeNull();
    render(entry('/risk'), null);
    expect(el().querySelector('nav')).toBeNull();
  });

  it("draws a destination's sections as links, in order, in a labelled nav", () => {
    render(entry('/insights'), section('/insights/analytics'));
    expect(el().querySelector('nav')!.getAttribute('aria-label')).toBe('Insights sections');
    expect(tabs()).toEqual([['Analytics', '/insights/analytics'], ['Research', '/insights/research'],
      ['Reports', '/insights/reports']]);
  });

  it('draws nothing on the Guide, a single page since v274', () => {
    render(entry('/guide'), null);
    expect(el().querySelector('nav')).toBeNull();
  });

  it('draws nothing on Trades or Calendar, single pages since v247', () => {
    render(entry('/trades'), null);
    expect(el().querySelector('nav')).toBeNull();
    render(entry('/calendar'), null);
    expect(el().querySelector('nav')).toBeNull();
  });

  it('marks only the active section as the current page', () => {
    render(entry('/insights'), section('/insights/research'));
    const current = [...el().querySelectorAll('a[aria-current="page"]')];
    expect(current.map((a) => a.textContent!.trim())).toEqual(['Research']);
    expect(current[0].classList).toContain('current');
    expect(el().querySelectorAll('a.segment.current')).toHaveLength(1);
  });

  it('marks nothing current when no section is active', () => {
    render(entry('/system'), null);
    expect(tabs()).toEqual([['Health', '/system'], ['Versions', '/system/versions']]);
    expect(el().querySelector('[aria-current]')).toBeNull();
  });

  it("grows each segment to the hit size and reuses sb-segmented's tokens, no literal colour", () => {
    expect(SOURCE_CSS).toMatch(/\.segment \{[^}]*min-height: var\(--control-h\)/);
    expect(SOURCE_CSS).toMatch(/\.segment \{[^}]*min-width: var\(--hit-min\)/);
    expect(ruleBody(componentCss('app/shell/section-tabs.ts'), '.current')).toBe('color: var(--text);');
    expect(ruleBody(componentCss('app/shell/section-tabs.ts'), '.segment-indicator')).toBe('top: 0; bottom: 0; z-index: 0; background: var(--accent-soft);');
    expect(SOURCE_CSS).toMatch(/\.track \{[^}]*overflow-x: auto/);
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
  });

  it('is drawn by the shell alone: no workspace renders it', () => {
    const drawers = allSources()
      .filter((file) => file.name.startsWith('app/workspaces/') && file.source.includes('sb-section-tabs'))
      .map((file) => file.name);
    expect(drawers).toEqual([]);
  });
});

/* Spec v256 §1: the section tabs' pill slides within one destination; a new
 * destination's sections jump into place. Links are spied at i * 90px. */
describe('SectionTabs sliding pill (v256 §1)', () => {
  let fixture: ComponentFixture<SectionTabs>;
  let spies: { mockRestore(): void }[];

  beforeEach(() => {
    spies = [
      vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
        return this.classList.contains('segment') ? 90 : 0;
      }),
      vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) {
        return [...(this.parentElement?.children ?? [])].indexOf(this) * 90;
      }),
    ];
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([{ path: '**', component: Blank }])],
    });
    fixture = TestBed.createComponent(SectionTabs);
  });

  afterEach(() => spies.forEach((spy) => spy.mockRestore()));

  async function show(navEntry: NavEntry | null, active: NavSection | null) {
    fixture.componentRef.setInput('entry', navEntry);
    fixture.componentRef.setInput('active', active);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  const pill = () => (fixture.nativeElement as HTMLElement).querySelector('.segment-indicator') as HTMLElement;

  it('draws one pill, last in the nav, hidden from assistive tech, under the current section', async () => {
    await show(entry('/insights'), section('/insights/research'));
    const nav = (fixture.nativeElement as HTMLElement).querySelector('nav')!;
    expect(nav.querySelectorAll('.sb-indicator')).toHaveLength(1);
    expect(nav.lastElementChild).toBe(pill());
    expect(pill().getAttribute('aria-hidden')).toBe('true');
    expect(pill().style.transform).toBe('translateX(90px) scaleX(90)');
    expect(pill().classList).not.toContain('ready');
  });

  it('slides to another section of the same destination', async () => {
    await show(entry('/insights'), section('/insights/research'));
    await show(entry('/insights'), section('/insights/reports'));
    expect(pill().style.transform).toBe('translateX(180px) scaleX(90)');
    expect(pill().classList).toContain('ready');
  });

  it("jumps into place on a new destination's sections", async () => {
    await show(entry('/insights'), section('/insights/research'));
    await show(entry('/insights'), section('/insights/reports'));
    await show(entry('/system'), section('/system/versions'));
    expect(pill().style.transform).toBe('translateX(90px) scaleX(90)');
    expect(pill().classList).not.toContain('ready');
  });

  it('hides the pill when no section is current', async () => {
    await show(entry('/system'), null);
    expect(pill().style.visibility).toBe('hidden');
  });
});
