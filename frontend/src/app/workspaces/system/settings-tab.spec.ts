import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { describe, expect, it, vi } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { SettingField, Settings } from '../../api/models';
import { SystemStore } from '../../stores/system.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { SettingsTab, SETTINGS_RESTART_HINT } from './settings-tab';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';

function payload(overrides: Partial<Settings> = {}): Settings {
  return { sections: [], audit: [], restart_available: false, ...overrides };
}

function seed(): { fixture: ComponentFixture<SettingsTab>; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      SystemStore,
    ],
  });
  const store = TestBed.inject(SystemStore);
  store.loadSettings();
  const fixture = TestBed.createComponent(SettingsTab);
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

describeFirstLoadStatesContract('SettingsTab', () => {
  const { fixture, backend } = seed();
  return {
    fixture,
    failFirstLoad: async () => {
      backend
        .expectOne('/api/v1/system/settings')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('SettingsTab states', () => {
  it('shows the schema with no skeleton once settings has loaded', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/system/settings').flush(payload());
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.skeleton')).toBeNull();
    expect(el.querySelector('.failed')).toBeNull();
  });

  it('shows an empty filter result muted, not as a warning', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/settings-tab.ts'), 'utf8');
    expect(src).toMatch(/<p class="no-match" role="status">\s*No setting matches\./);
    const rule = ruleBody(componentCss('app/workspaces/system/settings-tab.ts'), '.no-match');
    expect(rule).toContain('var(--text-muted)');
  });
});

/* -- v95 D3 -- touch targets and a collapsing field grid -------------------- */

describe('System settings touch targets', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/settings-tab.ts'), 'utf8');
  const srcCss = componentCss('app/workspaces/system/settings-tab.ts');

  // .restart is a status pill ("Restart required to take effect"), not a
  // button -- a plain <span> with no click handler and cursor: help. Only
  // .reset (a real per-field button, store.resetField(field)) needs the
  // shared control height; the plan's own sketch named .restart too, but
  // inflating a non-interactive span to 44px has nothing to accomplish.
  it('.reset meets the shared control height', () => {
    const rule = srcCss.match(/\.reset\s*\{[^}]*\}/s)?.[0] ?? '';
    expect(rule).not.toBe('');
    expect(rule).toMatch(/min-height:\s*var\(--control-h\)/);
  });

  it('.restart stays a plain status pill, not a control', () => {
    expect(src).toMatch(/<span class="restart"/);
  });

  it('field grid collapses rather than overflowing a narrow panel', () => {
    expect(srcCss).toMatch(/minmax\(\s*min\(100%,\s*260px\)/);
  });
});

describe('SettingsTab restart mark (v194 A3)', () => {
  it('explains the restart mark in a hint beside it, not a native title', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    const sections = [{
      name: 'Discord', icon: 'settings', description: '',
      fields: [{
        key: 'tok', label: 'tok', type: 'str', value: 'x', default: 'x', help: '',
        min: null, max: null, step: null, options: [], sensitive: false, hot_reloadable: false,
      }],
    }];
    backend.expectOne('/api/v1/system/settings').flush(payload({ sections }));
    await fixture.whenStable();
    fixture.detectChanges();
    const restart = (fixture.nativeElement as HTMLElement).querySelector('.restart')!;
    expect(restart.hasAttribute('title')).toBe(false);
    expect(restart.nextElementSibling!.querySelector('[role="tooltip"]')!.textContent!.trim()).toBe(SETTINGS_RESTART_HINT);
  });
});

/* -- v179 §6b.5 -- the settings category rail fades and reveals ----------- */

function field(key: string): SettingField {
  return {
    key, label: key, type: 'str', value: 'x', default: 'x', help: '',
    min: null, max: null, step: null, options: [], sensitive: false, hot_reloadable: true,
  };
}

const RAIL_SECTIONS = ['Discord', 'Scanning', 'Pipeline', 'Risk'].map((name) => ({
  name, icon: 'settings', description: '', fields: [field(name.toLowerCase())],
}));

function railGeometry(el: HTMLElement, scrollWidth: number, clientWidth: number, scrollLeft: number): void {
  Object.defineProperty(el, 'scrollWidth', { configurable: true, value: scrollWidth });
  Object.defineProperty(el, 'clientWidth', { configurable: true, value: clientWidth });
  Object.defineProperty(el, 'scrollLeft', { configurable: true, writable: true, value: scrollLeft });
}

describe('Settings category rail (v179 §6b.5)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/settings-tab.ts'), 'utf8');
  const srcCss = componentCss('app/workspaces/system/settings-tab.ts');
  async function loaded() {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/system/settings').flush(payload({ sections: RAIL_SECTIONS }));
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    return { fixture, el, rail: el.querySelector('nav.category-rail') as HTMLElement };
  }

  it('fades the far edge while more categories sit off-screen', async () => {
    const { fixture, el, rail } = await loaded();
    railGeometry(rail, 700, 358, 0);
    rail.dispatchEvent(new Event('scroll'));
    fixture.detectChanges();
    const strip = el.querySelector('.rail-strip')!;
    expect(strip.classList).toContain('fade-end');
    expect(strip.classList).not.toContain('fade-start');
  });

  it('brings the chosen category into view along the rail', async () => {
    const { fixture, rail } = await loaded();
    railGeometry(rail, 700, 358, 0);
    const risk = [...rail.querySelectorAll('button')].find((b) => b.textContent!.includes('Risk'))!;
    vi.spyOn(rail, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 358, 44));
    vi.spyOn(risk, 'getBoundingClientRect').mockReturnValue(new DOMRect(600, 0, 100, 44));
    risk.click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(rail.scrollLeft).toBe(342);
  });

  it('draws the fades with the same gradient as sb-tab-bar', () => {
    expect(srcCss).toMatch(/\.rail-strip::before \{[^}]*linear-gradient\(to right, var\(--bg\), transparent\)/);
    expect(ruleBody(srcCss, '.rail-strip.fade-start::before, .rail-strip.fade-end::after')).toBe('opacity: 1;');
  });

  it('re-measures on window resize and lets the strip shrink in the phone layout', () => {
    expect(src).toContain(`'(window:resize)': 'measureRail()'`);
    expect(srcCss).toMatch(/\.rail-strip\s*\{[^}]*min-width:\s*0;/);
  });
});

describe('SettingsTab after System moved onto sb-page (v195 Phase 4)', () => {
  it('leaves Discard to the page header and keeps the count, Preview and Save in the save bar', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/system/settings').flush(payload({ sections: RAIL_SECTIONS }));
    await fixture.whenStable();
    const store = TestBed.inject(SystemStore);
    store.edit(store.fields()[0], 'changed');
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const bar = el.querySelector('.bar.unsaved')!;
    expect(bar.textContent).toContain('1 unsaved change');
    expect([...bar.querySelectorAll('button')].map((b) => b.textContent!.trim()))
      .toEqual(['Preview changes', 'Save']);
    expect(el.querySelector('sb-confirm-dialog')).toBeNull();
  });
});

describe('SettingsTab voice block (v227)', () => {
  it('renders the voice block while the settings payload is still loading', () => {
    const { fixture } = seed();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.skeleton')).toBeTruthy();
    expect(el.querySelector('sb-voice-settings')).toBeTruthy();
  });

  it('keeps the voice block outside sb-async, before Recent changes', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/workspaces/system/settings-tab.ts'), 'utf8');
    const asyncEnd = source.indexOf('</sb-async>');
    const voice = source.indexOf('<sb-voice-settings />');
    const recent = source.indexOf('<sb-panel heading="Recent changes">');
    expect(asyncEnd).toBeGreaterThan(0);
    expect(voice).toBeGreaterThan(asyncEnd);
    expect(voice).toBeLessThan(recent);
  });
});
