import { HttpTestingController } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { from, of } from 'rxjs';

import { GuideStore } from '../../stores/guide.store';
import { goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { ViewportService } from '../../ui/breakpoints';
import { Guide } from './guide';
import { describePageMemoryContract } from '../../../testing/page-memory.contract';

const INDEX = { chapters: [
  { slug: 'what-it-is', title: 'What the bot is (and isn’t)', order: 1, reviewed_for: '2.19.2',
    headings: [{ level: 2, text: 'Swing horizons', anchor: 'swing-horizons' }] },
  { slug: 'glossary', title: 'Glossary', order: 12, reviewed_for: '2.19.1',
    headings: [{ level: 3, text: 'R multiple', anchor: 'r-multiple' }] },
] };
const CHAPTER = { slug: 'what-it-is', title: 'What the bot is', reviewed_for: '2.19.2', markdown: '## Swing horizons' };

describePageMemoryContract('Guide', () => ({
  configure: () => {
    TestBed.configureTestingModule({
      providers: goldenProviders([
        { provide: ActivatedRoute, useValue: { fragment: of(null) } },
        { provide: ViewportService, useValue: { viewport: signal('lg'), isPhone: signal(false), isNarrow: signal(false) } },
      ]),
    });
  },
  golden: {
    key: '/insights/guide', providers: [GuideStore], component: Guide,
    load: (injector) => from(injector.get(GuideStore).ensureLoaded()),
    respond: respondWith({ '/api/v1/guide': INDEX }),
    // The chapter body is the component's own follow-up read, opened only once the index has
    // rendered, so `respond` is too early for it: answer it before the capture.
    afterRender: () => TestBed.inject(HttpTestingController)
      .match('/api/v1/guide/what-it-is').forEach((request) => request.flush(CHAPTER)),
  },
  memoryContains: ['Glossary'],
}));
