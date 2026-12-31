import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { ApplicationRef, Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { describe, expect, it } from 'vitest';

import { BAR_HEADING_SELECTOR, createHeadingFocuser, focusWorkspaceHeading, provideRouteFocus } from './route-focus';

@Component({ template: '' })
class Blank {}

/** v277 §3.1: the page's one h1 is the top bar's. */
const bar = (title: string): string => `<header class="topbar"><h1 class="bar-title">${title}</h1></header>`;

describe('createHeadingFocuser', () => {
  it('leaves focus alone when the page opens, then focuses the heading on later route changes', () => {
    document.body.innerHTML = `${bar('Dashboard')}<main class="workspace"></main>`;
    const focus = createHeadingFocuser(document);
    focus();
    expect(document.activeElement?.tagName).toBe('BODY');
    focus();
    expect(document.activeElement?.textContent).toBe('Dashboard');
  });
});

describe("focusWorkspaceHeading (v277 §3.1: the bar's h1)", () => {
  it('reads the bar heading selector, re-exported from ui/focus-heading', () => {
    expect(BAR_HEADING_SELECTOR).toBe('header.topbar h1');
  });

  it("moves focus to the bar's h1", () => {
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"></main>`;
    focusWorkspaceHeading(document);
    expect(document.activeElement?.tagName).toBe('H1');
  });

  it('makes the heading programmatically focusable without adding a tab stop', () => {
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"></main>`;
    focusWorkspaceHeading(document);
    expect(document.querySelector('h1')!.getAttribute('tabindex')).toBe('-1');
  });

  it('does nothing when the bar has no heading yet', () => {
    document.body.innerHTML = '<header class="topbar"></header><main class="workspace"></main>';
    expect(() => focusWorkspaceHeading(document)).not.toThrow();
  });

  it("focuses the bar's h1, never a heading inside the workspace", () => {
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"><h1>Stray</h1></main>`;
    focusWorkspaceHeading(document);
    expect(document.activeElement?.textContent).toBe('Trades');
  });

  it('names no workspace heading selector in its source (v278 gate A2)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/shell/route-focus.ts'), 'utf8');
    expect(source).not.toContain('workspace h1');
  });
});

describe('provideRouteFocus', () => {
  /** A router wired to the focuser, opened on /trades, with focus parked on a control. */
  async function open() {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([{ path: 'trades', component: Blank }, { path: 'risk', component: Blank }]),
        provideRouteFocus(),
      ],
    });
    document.body.innerHTML = `${bar('Trades')}<main class="workspace"><input></main>`;
    const router = TestBed.inject(Router);
    const go = async (url: string) => {
      await router.navigateByUrl(url);
      TestBed.inject(ApplicationRef).tick();
    };
    await go('/trades');
    document.querySelector('input')!.focus();
    return go;
  }

  it('leaves focus alone on a navigation that changes only the query or the fragment', async () => {
    const go = await open();
    await go('/trades?opened_from=2026-01-01');
    expect(document.activeElement?.tagName).toBe('INPUT');
    await go('/trades?opened_from=2026-01-01#rows');
    expect(document.activeElement?.tagName).toBe('INPUT');
  });

  it('moves focus to the heading when the path changes', async () => {
    const go = await open();
    await go('/risk?tab=heat');
    expect(document.activeElement).toBe(document.querySelector('header.topbar h1'));
  });
});
