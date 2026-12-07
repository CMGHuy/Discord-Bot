import { HttpTestingController } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { from, of } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { GuideStore } from '../../stores/guide.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { ViewportService } from '../../ui/breakpoints';
import { Guide } from './guide';

const INDEX = { chapters: [
  { slug: 'what-it-is', title: 'What the bot is (and isn’t)', order: 1, reviewed_for: '2.19.2',
    headings: [{ level: 2, text: 'Swing horizons', anchor: 'swing-horizons' }] },
  { slug: 'glossary', title: 'Glossary', order: 12, reviewed_for: '2.19.1',
    headings: [{ level: 3, text: 'R multiple', anchor: 'r-multiple' }] },
] };
const CHAPTER = { slug: 'what-it-is', title: 'What the bot is', reviewed_for: '2.19.2', markdown: '## Swing horizons' };

describe('Guide from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({
      providers: goldenProviders([
        { provide: ActivatedRoute, useValue: { fragment: of(null) } },
        { provide: ViewportService, useValue: { viewport: signal('lg'), isPhone: signal(false), isNarrow: signal(false) } },
      ]),
    });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
      key: '/insights/guide', providers: [GuideStore], component: Guide,
      load: (injector) => from(injector.get(GuideStore).ensureLoaded()),
      respond: respondWith({ '/api/v1/guide': INDEX }),
      // The chapter body is the component's own follow-up read, opened only once the index has
      // rendered, so `respond` is too early for it: answer it before the capture.
      afterRender: () => TestBed.inject(HttpTestingController)
        .match('/api/v1/guide/what-it-is').forEach((request) => request.flush(CHAPTER)),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('Glossary');
  });
});
