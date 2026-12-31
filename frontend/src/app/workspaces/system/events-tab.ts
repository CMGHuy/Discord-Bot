import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, TemplateRef, computed, effect, inject, input, output, untracked, viewChild,
} from '@angular/core';

import { EventErrorRow, EventProviderRow, EventRateLimitRow, EventsSummary } from '../../api/models';
import { EVENT_RANGES, EventRange, SystemStore, eventRangeFrom } from '../../stores/system.store';
import { Button } from '../../ui/button';
import { DataTable } from '../../ui/data-table/data-table';
import { ColumnDef, EmptyState, RowContext } from '../../ui/data-table/data-table.types';
import { ViewportService } from '../../ui/breakpoints';
import { dateTime, num, share } from '../../ui/format';
import { ControlRow, Panel } from '../../ui/layout';
import { PanelError } from '../../ui/panel-error';
import { SegmentOption, Segmented } from '../../ui/segmented';

export const TOP_ERRORS_TABLE = 'system-events-top-errors';
export const RATELIMIT_SERVICES = ['alpaca', 'yfinance', 'discord'] as const;

/** Date of the first production event file (V261-24). */
export const EVENTS_SINCE: string | null = '2026-12-09';

const ERROR_OUTCOMES = ['error', 'timeout', 'ratelimited'] as const;

/** Share of calls that failed; `empty` is an answer, not an error. */
export function errorShare(row: EventProviderRow): number | null {
  if (!row.calls) return null;
  const failed = ERROR_OUTCOMES.reduce((sum, key) => sum + (row.outcomes[key] ?? 0), 0);
  return (failed / row.calls) * 100;
}

/** Each source's share of the summed counts, in the payload's order. */
export function sourceShares(bySource: Record<string, number>): { source: string; pct: number }[] {
  const entries = Object.entries(bySource);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  return total > 0 ? entries.map(([source, count]) => ({ source, pct: (count / total) * 100 })) : [];
}

/** Hits per service: the known three first (0 when absent), others in first-seen order. */
export function serviceHits(rows: EventRateLimitRow[]): { service: string; hits: number }[] {
  const hits = new Map<string, number>(RATELIMIT_SERVICES.map((service) => [service, 0]));
  for (const row of rows) hits.set(row.service, (hits.get(row.service) ?? 0) + row.hits);
  return [...hits].map(([service, count]) => ({ service, hits: count }));
}

const plural = (n: number, word: string): string => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Footer naming what the read skipped, or null on a clean read. */
export function partialText(summary: EventsSummary): string | null {
  if (summary.lines_skipped <= 0 && summary.files_failed.length === 0) return null;
  return `${plural(summary.files.length, 'file')} read · ${plural(summary.lines_skipped, 'line')} skipped · `
    + `${plural(summary.files_failed.length, 'file')} unreadable`;
}

export function isEmptySummary(summary: EventsSummary): boolean {
  return summary.files.length === 0 && summary.files_failed.length === 0;
}

export function emptyText(since: string | null): string {
  return `No events in this range. Weekends write none. Events start on ${since ?? 'the day v261 ships'}.`;
}

/** A number with its unit, or null (rendered n/a) when absent. */
export function figure(value: number | null, unit: string, decimals: number): string | null {
  return value === null ? null : `${num(value, decimals)} ${unit}`;
}

/** System › Events (v261): range control and four cards over one summary.
 *
 * It never polls: a cold 10-day read is seconds of CPU on the one admin
 * worker, so it loads on open, on a range change and on Refresh only. The
 * Providers card names its source ("from event files") because it is not the
 * live `provider-health-panel`. */
@Component({
  selector: 'sb-events-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [NgTemplateOutlet, ControlRow, Panel, PanelError, Segmented, Button, DataTable],
  host: { '[class.phone]': 'phone()' },
  styleUrl: './events-tab.component.scss',
  template: `
    <ng-template #fig let-v>
      @if (v !== null) { <span class="num">{{ v }}</span> } @else { <span class="na muted">n/a</span> }
    </ng-template>
    <sb-control-row>
      <sb-segmented semantics="radiogroup" label="Event range" [options]="rangeOptions"
        [value]="'' + range()" (valueChange)="pick($event)" />
      <button sb-button type="button" data-action="refresh" [disabled]="loading()" (click)="reload()">Refresh</button>
    </sb-control-row>
    <ng-template #typeCell let-r><span class="cell-label">Type</span><span class="wrap">{{ r.exc_type }}</span></ng-template>
    <ng-template #countCell let-r><span class="cell-label">Count</span><span class="wrap">{{ count(r.count) }}</span></ng-template>
    <ng-template #loggerCell let-r><span class="cell-label">Logger</span><span class="wrap">{{ r.logger }}</span></ng-template>
    <ng-template #seenCell let-r><span class="cell-label">Last seen</span><span class="wrap">{{ seen(r) }}</span></ng-template>
    @let st = state();
    @if (st.status === 'error') {
      <sb-panel heading="Events"><sb-panel-error [message]="st.error" (retry)="reload()" /></sb-panel>
    } @else if (st.status === 'ok' && st.data; as s) {
      @if (isEmpty(s)) {
        <p class="empty">{{ emptyMessage }}</p>
      } @else {
        <div class="cards">
          <sb-panel class="card" heading="Providers" data-card="providers">
            <p class="card-sub muted">from event files, {{ range() }}d</p>
            @for (p of s.providers; track p.provider + ':' + p.kind) {
              <div class="prov" [attr.data-provider]="p.provider + ':' + p.kind">
                <h3 class="prov-name">{{ p.provider }} · {{ p.kind }}</h3>
                <dl class="figs">
                  <div class="fig" data-fig="calls"><dt>Calls</dt><dd>{{ count(p.calls) }}</dd></div>
                  <div class="fig" data-fig="p50"><dt>p50</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(p.latency_ms_p50, 'ms', 0) }" /></dd></div>
                  <div class="fig" data-fig="p95"><dt>p95</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(p.latency_ms_p95, 'ms', 0) }" /></dd></div>
                  <div class="fig" data-fig="errors"><dt>Errors</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: pct(errorShare(p)) }" /></dd></div>
                </dl>
              </div>
            } @empty {
              <p class="muted">No provider calls in this range.</p>
            }
          </sb-panel>
          <sb-panel class="card" heading="Rate limits" data-card="ratelimits">
            <dl class="figs">
              @for (r of serviceHits(s.ratelimits); track r.service) {
                <div class="fig" [attr.data-fig]="r.service"><dt>{{ r.service }}</dt>
                  <dd>@if (r.hits > 0) { <span class="num">{{ r.hits }}</span> } @else { <span class="calm muted">none</span> }</dd></div>
              }
            </dl>
          </sb-panel>
          <sb-panel class="card" heading="Freshness" data-card="freshness">
            <dl class="figs">
              @let hasScans = s.freshness.scans > 0;
              <div class="fig" data-fig="age-p50"><dt>Quote age p50</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: hasScans ? fmt(s.freshness.age_s_p50, 's', 1) : null }" /></dd></div>
              <div class="fig" data-fig="age-p95"><dt>Quote age p95</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: hasScans ? fmt(s.freshness.age_s_p95, 's', 1) : null }" /></dd></div>
              @for (x of sources(s); track x.source) {
                <div class="fig" [attr.data-fig]="'share-' + x.source"><dt>{{ x.source }}</dt><dd><span class="num">{{ pct(x.pct) }}</span></dd></div>
              } @empty {
                <div class="fig" data-fig="share"><dt>Share</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: null }" /></dd></div>
              }
              <div class="fig" data-fig="missing"><dt>Missing</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: hasScans ? count(s.freshness.missing) : null }" /></dd></div>
            </dl>
          </sb-panel>
          <sb-panel class="card" heading="Latency" data-card="latency">
            <dl class="figs">
              <div class="fig" data-fig="scan-p50"><dt>Scan p50</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(s.scan.duration_s_p50, 's', 1) }" /></dd></div>
              <div class="fig" data-fig="scan-p90"><dt>Scan p90</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(s.scan.duration_s_p90, 's', 1) }" /></dd></div>
              <div class="fig" data-fig="post-p50"><dt>Signal → post p50</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(s.latency.signal_to_post_s.p50, 's', 1) }" /></dd></div>
              <div class="fig" data-fig="post-p90"><dt>Signal → post p90</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(s.latency.signal_to_post_s.p90, 's', 1) }" /></dd></div>
              <div class="fig" data-fig="detect-p50"><dt>Touch → detect p50</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(s.latency.touch_to_detect_s.p50, 's', 1) }" /></dd></div>
              <div class="fig" data-fig="detect-p90"><dt>Touch → detect p90</dt><dd><ng-container *ngTemplateOutlet="fig; context: { $implicit: fmt(s.latency.touch_to_detect_s.p90, 's', 1) }" /></dd></div>
            </dl>
          </sb-panel>
        </div>
        <sb-panel heading="Top errors" data-card="errors">
          <sb-data-table [rows]="s.errors" [columns]="errorColumns()" [visible]="errorVisible" [rowKey]="errorKey"
            [clientPaging]="phone() ? tableId : null" [fillPage]="false" phoneTap="emit" [emptyState]="noErrors" />
        </sb-panel>
        @if (partial(s); as text) { <p class="partial muted">{{ text }}</p> }
      }
    } @else {
      <div class="cards" aria-busy="true">
        @for (n of skeletons; track n) {
          <div class="card skeleton"><span class="skeleton-bar"></span><span class="skeleton-bar"></span><span class="skeleton-bar"></span></div>
        }
      </div>
    }
  `,
})
export class EventsTab {
  readonly range = input.required<EventRange>();
  readonly rangeChange = output<EventRange>();

  protected readonly store = inject(SystemStore);
  protected readonly phone = inject(ViewportService).isPhone;
  protected readonly tableId = TOP_ERRORS_TABLE;
  protected readonly errorVisible = ['exc_type', 'logger', 'count', 'last_seen'];
  protected readonly errorKey = (r: EventErrorRow): string => `${r.exc_type}|${r.logger}`;
  protected readonly noErrors: EmptyState = { title: 'No errors in this range.', reason: 'An error appears here when one is logged in this range.' };
  private readonly typeCell = viewChild.required<TemplateRef<RowContext<EventErrorRow>>>('typeCell');
  private readonly countCell = viewChild.required<TemplateRef<RowContext<EventErrorRow>>>('countCell');
  private readonly loggerCell = viewChild.required<TemplateRef<RowContext<EventErrorRow>>>('loggerCell');
  private readonly seenCell = viewChild.required<TemplateRef<RowContext<EventErrorRow>>>('seenCell');
  protected readonly errorColumns = computed<ColumnDef<EventErrorRow>[]>(() => [
    { key: 'exc_type', header: 'Type', value: (r) => r.exc_type, cell: this.typeCell(), compact: { line: 1, order: 1 } },
    { key: 'logger', header: 'Logger', value: (r) => r.logger, cell: this.loggerCell(), compact: { line: 2, order: 1 } },
    {
      key: 'count', header: 'Count', numeric: true, value: (r) => this.count(r.count),
      cell: this.countCell(), compact: { line: 1, order: 2 },
    },
    {
      key: 'last_seen', header: 'Last seen', value: (r) => dateTime(r.last_seen),
      cell: this.seenCell(), compact: { line: 2, order: 2 },
    },
  ]);
  protected readonly state = computed(() => this.store.eventsState());
  protected readonly loading = computed(() => ['idle', 'loading'].includes(this.state().status));
  protected readonly rangeOptions: SegmentOption[] =
    EVENT_RANGES.map((days) => ({ value: String(days), label: `${days}d` }));
  protected readonly skeletons = [0, 1, 2, 3];
  protected readonly emptyMessage = emptyText(EVENTS_SINCE);
  protected readonly errorShare = errorShare;
  protected readonly serviceHits = serviceHits;
  protected readonly fmt = figure;
  protected readonly isEmpty = isEmptySummary;
  protected readonly partial = partialText;

  constructor() {
    effect(() => {
      const range = this.range();
      untracked(() => this.store.loadEvents(range));
    });
  }

  protected sources(summary: EventsSummary): { source: string; pct: number }[] {
    return summary.freshness.scans > 0 ? sourceShares(summary.freshness.by_source) : [];
  }

  protected seen(row: EventErrorRow): string { return dateTime(row.last_seen); }

  protected count(value: number): string { return num(value, 0); }

  protected pct(value: number | null): string | null { return value === null ? null : share(value, 1); }

  protected pick(value: string): void { this.rangeChange.emit(eventRangeFrom(value)); }

  protected reload(): void { this.store.loadEvents(this.range()); }
}
