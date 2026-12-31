import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  untracked,
  viewChild,
} from '@angular/core';

import {
  LOG_LEVELS,
  LOG_LINE_CHOICES,
  LogSource,
  SystemStore,
} from '../../stores/system.store';
import { asyncInputs, Async } from '../../ui/async';
import { Button } from '../../ui/button';
import { Checkbox, Select, SelectOption } from '../../ui/form-controls';
import { Panel } from '../../ui/layout';
import { Freshness } from '../../ui/freshness';
import { Toolbar, ToolbarControl } from '../../ui/toolbar';

/**
 * v95 D4 — `sb-control-row` force-stacks below 640px, turning short
 * controls into screen-wide blocks above the log. `source` and `refresh` are
 * how you pick and load what you're reading, so they stay put; `raw` is a
 * convenience link and steps back first. Clearing the log is destructive
 * and lives in the page header since v195 (Phase 4).
 * None is a filter (v277 §2.3): the level checkboxes below the toolbar say
 * how many lines they hide, so this toolbar shows no filter chips and no
 * Clear all.
 */
export const LOG_CONTROLS: ToolbarControl[] = [
  { id: 'source', label: 'Log source', inlineFrom: 'xs' },
  { id: 'refresh', label: 'Refresh', inlineFrom: 'xs' },
  { id: 'raw', label: 'Raw log', inlineFrom: 'sm' },
];

/**
 * The log tail — bot, admin or refresher, with a raw view. Clearing it is the page header's (v195 Phase 4).
 *
 * **No auto-refresh timer.** The Jinja page reloaded itself; here the
 * refresh is a button, because a log that updates on a timer looks live
 * without being live, and the moment that matters is when someone is
 * reading a traceback that a reload would scroll away.
 */
@Component({
  selector: 'sb-logs-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, Button, Checkbox, Select, Toolbar, Freshness, Async],
  template: `
    <sb-panel [heading]="store.logs()?.path ?? 'Log'">
      <sb-toolbar panel-actions [controls]="controls">
        <!-- The @for is content, not the slotted element -- wrapped in a
             stable div so sb-toolbar reparents one node, matching its
             docstring's rule against slotting inside a host-side @for. -->
        <div slot="source">
          @for (source of sources; track source) {
            <button
              sb-button
              [variant]="store.logSource() === source ? 'secondary' : 'ghost'"
              type="button"
              [attr.aria-pressed]="store.logSource() === source"
              (click)="store.setLogSource(source)"
            >
              {{ source }}
            </button>
          }
        </div>
        <button
          slot="refresh"
          sb-button
          variant="ghost"
          type="button"
          [loading]="store.logsLoading()"
          (click)="store.loadLogs()"
        >
          Refresh
        </button>
        <!-- A real link: the raw endpoint is text/plain and the browser
             renders it better than any viewer built here would. -->
        <a slot="raw" class="raw sb-hit" [href]="rawUrl()" target="_blank" rel="noopener">Raw</a>
      </sb-toolbar>
      <!-- Logs have no producer timestamp. “age unknown” is the honest
           per-panel answer until the API grows one; it is not a false Live. -->
      <sb-freshness [at]="null" />

      @if (store.logsMessage(); as message) {
        <p class="message" role="status">{{ message }}</p>
      }

      <!-- SR57. The tail migrated as text; the tools for reading it did not.
           Level checkboxes filter what is already here; the line count
           refetches, because filtering a 500-line response cannot show line
           501. -->
      <div class="triage">
        <div class="levels" role="group" aria-label="Log levels">
          @for (level of levels; track level) {
            <sb-checkbox
              [label]="level"
              [checked]="store.logLevels()[level]"
              (checkedChange)="store.setLogLevel(level, $event)"
            />
          }
        </div>

        <sb-select
          class="count"
          label="Lines"
          [options]="lineOptions"
          [value]="store.logLines().toString()"
          (valueChange)="store.setLogLines(+$event)"
        />

        @if (store.hiddenLogLines(); as hidden) {
          <!-- Said out loud: a filter that silently removes most of a log is
               indistinguishable from a log that is nearly empty. -->
          <span class="hidden-count">{{ hidden }} lines hidden by filter</span>
        }
      </div>

      <sb-async
        [loading]="logsAsync().loading"
        [error]="logsAsync().error"
        [empty]="logsAsync().empty"
        [refreshing]="logsAsync().refreshing" [stale]="logsAsync().stale" [asOf]="logsAsync().asOf"
        emptyReason="no-data-yet"
        emptyTitle="This log is empty"
        emptyWhen="Lines appear here as soon as something is written to this log."
        shape="panel" [size]="{ rows: 15 }"
        (retry)="store.loadLogs()"
      >
        @if (store.logs(); as logs) {
          <!-- A <pre>, not a table: log lines are already formatted and any
               attempt to structure them here would be guessing at a format
               the bot is free to change. -->
          <!-- SR63. Whole lines carry the level class, matching
               logs.html:80-113: colouring only the [ERROR] token leaves the
               message that matters indistinguishable at a glance. -->
          <pre class="log" #logBox (scroll)="onLogScroll()">@for (line of store.visibleLogLines(); track $index) {<span
              class="log-line"
              [class]="line.level ? 'lvl-' + line.level.toLowerCase() : ''"
            >{{ line.text }}
</span>}</pre>
          @if (!store.visibleLog()) {
            <p class="none">Every line is filtered out. Check a level above.</p>
          }
          <p class="meta">Last {{ logs.lines }} lines · {{ logs.path }}</p>
        }
      </sb-async>
    </sb-panel>
  `,
  styleUrl: './logs-tab.component.scss',
})
export class LogsTab {
  protected readonly store = inject(SystemStore);
  protected readonly controls = LOG_CONTROLS;

  protected readonly logsAsync = computed(() =>
    asyncInputs(
      { data: this.store.logs, loading: this.store.logsLoading, error: this.store.logsError },
      { isEmpty: (logs) => !logs.content },
    ),
  );

  protected readonly sources: LogSource[] = ['bot', 'admin', 'refresher'];

  /** SR57 — driven off the store's constants, so the filter can never offer
   *  a level the parser does not recognise. */
  protected readonly levels = LOG_LEVELS;
  /** `sb-select`'s options, string-valued -- the line count is the value
   *  itself, not just a label. */
  protected readonly lineOptions: SelectOption[] = LOG_LINE_CHOICES.map((choice) => ({
    value: String(choice),
    label: String(choice),
  }));

  private readonly logBox = viewChild<ElementRef<HTMLElement>>('logBox');

  /**
   * SR63 — open at the newest lines, and stay there across a refresh.
   *
   * `logs.html:143-146`'s rule, kept: only auto-scroll when the reader was
   * ALREADY within 60px of the bottom. Someone who has scrolled up to read a
   * traceback is reading it, and yanking them back down on the next refresh
   * is how a log viewer becomes unusable at exactly the moment it matters.
   *
   * The first render always scrolls, because there is no scroll position to
   * preserve yet and the tail is what a log is for.
   */
  private wasAtBottom = true;

  private readonly keepAtBottom = effect(() => {
    this.store.visibleLogLines();          // re-run whenever the tail changes
    const box = untracked(() => this.logBox()?.nativeElement);
    if (!box) return;
    if (this.wasAtBottom) box.scrollTop = box.scrollHeight;
  });

  protected onLogScroll(): void {
    const box = this.logBox()?.nativeElement;
    if (!box) return;
    this.wasAtBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 60;
  }

  protected rawUrl(): string {
    return this.store.rawLogUrl(this.store.logSource());
  }
}
