import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { AnalyticsStore, AnalyticsTab } from '../../stores/analytics.store';
import { ConnectionStore } from '../../stores/connection.store';
import { SessionStore } from '../../stores/session.store';
import { Analytics } from './analytics';

/** Panels of each performance tab that wait on a payload (v249 § 7). */
const PANELS: Record<'overview' | 'attribution' | 'execution' | 'edge', number> = {
  overview: 6, attribution: 8, execution: 5, edge: 4,
};
const ERRORS = [
  'performanceError', 'equityCurveError', 'strategiesError', 'byDimensionError', 'heatGridError',
  'rHistogramError', 'dailyRError', 'byHorizonError', 'byDirectionError', 'byDowError', 'exitQualityError', 'journalError', 'calibrationError',
] as const;

describe('Analytics tabs show per-panel skeletons while loading (v249)', () => {
  let fixture: ComponentFixture<Analytics>;
  let store: InstanceType<typeof AnalyticsStore>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: ConnectionStore, useValue: { currency: signal('$') } },
      AnalyticsStore,
    ] });
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'admin', role: 'admin' });
    store = TestBed.inject(AnalyticsStore);
    fixture = TestBed.createComponent(Analytics);
  });

  const open = (tab: AnalyticsTab): HTMLElement => {
    store.setTab(tab, false);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  };

  for (const [tab, panels] of Object.entries(PANELS) as [AnalyticsTab, number][]) {
    it(`${tab}: every waiting panel shows a skeleton, never an empty chart or a measured-zero claim`, () => {
      const el = open(tab);
      expect(el.querySelectorAll(`sb-${tab}-tab sb-async.pending .skeleton`)).toHaveLength(panels);
      // Edge's two tables keep their own empty state; no panel may claim a measured zero.
      expect(el.querySelector(`sb-${tab}-tab sb-empty-state[reason="measured-zero"]`)).toBeNull();
    });

    it(`${tab}: a failed payload replaces its skeleton with the panel's own state`, () => {
      patchState(unprotected(store), Object.fromEntries(ERRORS.map((key) => [key, 'The admin is not responding.'])));
      const el = open(tab);
      expect(el.querySelectorAll(`sb-${tab}-tab sb-async.pending`)).toHaveLength(0);
    });
  }
});
