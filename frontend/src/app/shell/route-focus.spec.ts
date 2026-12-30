import { ApplicationRef, Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { describe, expect, it } from 'vitest';

import { createHeadingFocuser, focusWorkspaceHeading, provideRouteFocus } from './route-focus';

@Component({ template: '' })
class Blank {}

describe('createHeadingFocuser', () => {
  it('leaves focus alone when the page opens, then focuses the heading on later route changes', () => {
    document.body.innerHTML = '<main class="workspace"><h1>Dashboard</h1></main>';
    const focus = createHeadingFocuser(document);
    focus();
    expect(document.activeElement?.tagName).toBe('BODY');
    focus();
    expect(document.activeElement?.tagName).toBe('H1');
  });
});

describe('focusWorkspaceHeading', () => {
  it('moves focus to the workspace heading', () => {
    document.body.innerHTML = '<main class="workspace"><h1>Trades</h1></main>';
    focusWorkspaceHeading(document);
    expect(document.activeElement?.tagName).toBe('H1');
  });

  it('makes the heading programmatically focusable without adding a tab stop', () => {
    document.body.innerHTML = '<main class="workspace"><h1>Trades</h1></main>';
    focusWorkspaceHeading(document);
    expect(document.querySelector('h1')!.getAttribute('tabindex')).toBe('-1');
  });

  it('does nothing when the workspace has no heading yet', () => {
    document.body.innerHTML = '<main class="workspace"></main>';
    expect(() => focusWorkspaceHeading(document)).not.toThrow();
  });

  it('focuses the page heading, never a heading outside the workspace (v195 correction 9)', () => {
    // The top bar leads with a breadcrumb list, not a heading; a stray h1
    // outside .workspace must never take focus from the page's own.
    document.body.innerHTML = '<header class="topbar"><nav aria-label="Breadcrumb"><ol><li>Review</li></ol></nav>'
      + '<h1>Stray</h1></header><main class="workspace"><h1>Trades</h1></main>';
    focusWorkspaceHeading(document);
    expect(document.activeElement?.textContent).toBe('Trades');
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
    document.body.innerHTML = '<main class="workspace"><h1>Trades</h1><input></main>';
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
    expect(document.activeElement?.tagName).toBe('H1');
  });
});
