import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';

import { FreshRequestService } from '../api/fresh-request.service';
import { PageMemoryService } from '../routing/page-memory.service';
import { EmptyStateComponent } from './empty-state';
import { Icon } from './icon';
import { Spinner } from './spinner';
import { LoadBar } from './load-bar';

/** Which empty this is. Not optional -- see the class comment. */
export type AsyncEmptyReason = 'no-data-yet' | 'measured-zero';

/** The placeholder's outline: a table (default), a panel, one figure, or a
 *  row of stat tiles on the strip grid (v186 D5). */
export type SkeletonShape = 'table' | 'panel' | 'figure' | 'tiles';

/** The shapes drawn as rows of cells. `'tiles'` has its own template branch. */
export type GridShape = Exclude<SkeletonShape, 'tiles'>;

/** The skeleton's size (v253 §3): rows and cols for a table, n for tiles. */
export interface SkeletonSize {
  rows?: number;
  cols?: number;
  n?: number;
}

const DEFAULT_SIZE: Required<SkeletonSize> = { rows: 6, cols: 4, n: 4 };

/** A whole count >= 1, or the fallback. */
const whole = (value: number | undefined, fallback: number) =>
  value !== undefined && Number.isFinite(value) && value >= 1 ? Math.floor(value) : fallback;

/** What each shape draws, so the returned size is the geometry on screen. */
const SIZE_RULES: Record<SkeletonShape, (size: Required<SkeletonSize>) => Required<SkeletonSize>> = {
  table: (size) => size,
  panel: (size) => ({ ...size, cols: 1 }),
  figure: (size) => ({ ...size, rows: 2, cols: 1 }),
  tiles: (size) => ({ ...size, rows: 1, cols: size.n }),
};

export function skeletonSize(shape: SkeletonShape, size: SkeletonSize): Required<SkeletonSize> {
  return SIZE_RULES[shape]({
    rows: whole(size.rows, DEFAULT_SIZE.rows),
    cols: whole(size.cols, DEFAULT_SIZE.cols),
    n: whole(size.n, DEFAULT_SIZE.n),
  });
}

/**
 * Rows of cell modifier classes for each grid shape (`''` is a plain cell).
 * Every cell keeps the table-row height (`--control-h`), so whatever
 * replaces the skeleton lands in the space it held and nothing reflows.
 */
const SKELETON_SHAPES: Record<GridShape, (rows: number, cols: number) => string[][]> = {
  table: (rows, cols) => Array.from({ length: rows }, () => Array.from({ length: cols }, () => '')),
  panel: (rows) => [['head'], ...Array.from({ length: Math.max(rows - 1, 0) }, () => [''])],
  figure: () => [['label'], ['value']],
};

export function skeletonGrid(shape: GridShape, rows: number, cols: number): string[][] {
  return SKELETON_SHAPES[shape](rows, cols);
}

/**
 * Bar widths by column index (v186 D5), repeating. A fixed sequence rather
 * than a random one, so a 4- and a 6-column skeleton are both deterministic
 * and a ragged right edge still reads as text, not as a progress bar.
 */
export const BAR_WIDTHS = ['40%', '65%', '30%', '55%'] as const;

export function barWidth(col: number): string {
  return BAR_WIDTHS[col % BAR_WIDTHS.length];
}

/**
 * The four states every fetch-backed region can be in, in one place.
 *
 * Before this, six of seven workspaces rendered nothing at all while
 * fetching, and an empty table looked identical whether the request failed,
 * the data had not arrived, or the answer was genuinely zero.
 *
 * emptyReason is required. known-traps.md records that this repo
 * contains empty tables which are measured answers rather than stubs. A table
 * showing no confluence setups because the scan found none is a RESULT;
 * rendering it like a failed fetch tells the reader the opposite of the
 * truth. Making the reason required means a call site that has not thought
 * about it does not compile.
 *
 * The loading branch is a SHAPED skeleton, not a spinner: it occupies the
 * geometry the loaded content will, so nothing reflows at the moment the
 * reader starts reading. A spinner swapped for a table moves every element on
 * the page. `shape` (required, v253 §3) picks the outline — a table, a
 * panel, a single figure or a row of stat tiles — and `size` its rows and
 * cols or its tile count; thin static bars (v277 §2.5) sit under a 3px top
 * bar (sb-load-bar) that marks it as loading (spec v253 §3); under OS reduced
 * motion the bar rests as a still strip
 * (styles/_motion.scss).
 *
 * Branch order is error > loading > empty > content, so a refetch that fails
 * reports the failure rather than spinning forever.
 *
 * v195 Phase 2: one style per state, in the panel body. Empty is
 * sb-empty-state (reason included), error is sb-panel-error's look on the
 * .failed / .retry classes, loading is the skeleton (bars in the strong
 * rule colour) or, for a refetch, the one grey sb-spinner ring.
 */
@Component({
  selector: 'sb-async',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent, Icon, LoadBar, Spinner],
  host: { '[attr.aria-busy]': 'loading() || showRefreshing() ? "true" : null' },
  template: `
    <!-- One region per sb-async, and therefore one per fetch-backed surface.
         Per-CELL live regions on a push-driven UI announce continuously,
         which is unusable — worse than silence. The caller supplies a
         summary ("3 trades updated"), not a running commentary. -->
    <span class="sr-only" aria-live="polite" aria-atomic="true">{{ announce() }}</span>
    @if (error(); as message) {
      <div class="failed" role="alert">
        <p class="failed-text">{{ message }}</p>
        <button class="retry" type="button" (click)="onRetry()">Retry</button>
      </div>
    } @else if (loading()) {
      <sb-load-bar class="load-bar" />
      @if (shape() === 'tiles') {
        <div class="skeleton shape-tiles" aria-hidden="true">
          <div class="sb-strip-grid sb-strip-fixed" [style.--strip-cols]="sized().cols">
            @for (tile of tiles(); track $index) {
              <div class="skeleton-tile">
                <span class="skeleton-bar label"></span>
                <span class="skeleton-bar value"></span>
              </div>
            }
          </div>
        </div>
      } @else {
        <div class="skeleton" [class]="'shape-' + shape()" aria-hidden="true">
          @for (row of grid(); track $index) {
            <div class="skeleton-row">
              @for (cell of row; track $index) {
                <span class="skeleton-cell" [class]="cell" [style.--bar-w]="barWidth($index)"></span>
              }
            </div>
          }
        </div>
      }
    } @else if (empty()) {
      <!-- v195 Phase 2: the one empty style, reason included. -->
      <sb-empty-state [title]="emptyTitle()" [hint]="emptyHint()" [kind]="emptyReason()" [reason]="emptyWhen()" />
    } @else {
      @if (showRefreshing() || showStale()) {
        <p class="refresh-chip" [class.stale]="showStale()">
          @if (showRefreshing()) {
            <sb-spinner aria-hidden="true" label="Updating" />
          }
          <span class="refresh-text">{{ chipText() }}</span>
        </p>
      }
      @if (showStale()) {
        <div class="retry-bar" role="alert">
          <p class="retry-text"><sb-icon class="glyph" name="risk" title="" />Refresh failed. Showing the last data.</p>
          <button class="retry" type="button" (click)="onRetry()">Retry</button>
        </div>
      }
      <div class="content" [class.stale]="showStale()">
        <ng-content />
      </div>
    }
  `,
  styleUrl: './async.component.scss',
})
export class Async {
  readonly loading = input(false);
  readonly error = input<string | null>(null);
  readonly empty = input(false);
  /** Required: this input IS acceptance gate G2. */
  readonly emptyReason = input.required<AsyncEmptyReason>();
  readonly emptyTitle = input.required<string>();
  readonly emptyHint = input<string | undefined>(undefined);
  /** v277 §2.5: when the data will appear, one sentence for sb-empty-state's `reason`. Required, like
   *  emptyReason: a call site that has not said when its rows arrive does not compile. */
  readonly emptyWhen = input.required<string>();
  /** v253 §3: refresh in place — asyncInputs().refreshing / .stale / .asOf (price time). */
  readonly refreshing = input(false);
  readonly stale = input(false);
  readonly asOf = input<string | null>(null);

  private readonly memory = inject(PageMemoryService);

  /** v249: a page served from memory carries one cue, sb-as-of-mark (updating,
   *  or refresh failed + its Retry). While the mark says so, this region's own
   *  chip, spinner, aria-busy and retry bar stay quiet: one indicator, one
   *  Retry, and the mark's Retry is the one that settles it. */
  protected readonly showRefreshing = computed(() => this.refreshing() && this.memory.served()?.status !== 'updating');
  protected readonly showStale = computed(() => this.stale() && this.memory.served()?.status !== 'failed');

  protected readonly chipText = computed(() => {
    const at = this.asOf();
    if (at) return `as of ${at}`;
    return this.refreshing() ? 'updating' : 'not updated';
  });
  /** The placeholder's outline while loading (v168 §3 #4). Required since
   *  v253 §3: a call site says what it is loading, so no page inherits a
   *  table skeleton over a chart. */
  readonly shape = input.required<SkeletonShape>();
  /** The skeleton's size (v253 §3): rows and cols for a table, n for tiles.
   *  A key left unset takes the default (6 rows of 4 cells, 4 tiles). */
  readonly size = input<SkeletonSize>({});

  protected readonly sized = computed(() => skeletonSize(this.shape(), this.size()));
  /** A short summary of what just changed, or null. Announced politely. */
  readonly announce = input<string | null>(null);

  readonly retry = output<void>();

  private readonly fresh = inject(FreshRequestService);

  /** v171 D2: Retry is each page's own refresh control, so the reload it
   *  triggers fetches fresh market data instead of reusing the cache. The
   *  parent's handler runs synchronously inside emit(). */
  protected onRetry(): void {
    this.fresh.markFresh(() => this.retry.emit());
  }

  protected readonly grid = computed(() => {
    const shape = this.shape();
    return shape === 'tiles' ? [] : skeletonGrid(shape, this.sized().rows, this.sized().cols);
  });

  /** 'tiles': n tiles on the strip grid (v253 §3). */
  protected readonly tiles = computed(() => Array.from({ length: this.sized().n }, (_, i) => i));

  protected readonly barWidth = barWidth;
}

export interface AsyncSource<T> {
  data: () => T | null;
  loading: () => boolean;
  error: () => string | null;
}

export interface AsyncInputs {
  loading: boolean;
  error: string | null;
  empty: boolean;
  refreshing: boolean; // a load in flight over data on screen
  stale: boolean; // the last load failed over data on screen
  asOf: string | null; // the payload's price time, local HH:MM:SS
}

/** An ISO instant as local `HH:MM:SS`, or null when absent or unparseable (v253 §3). */
export function priceClock(iso: string | null): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  const two = (n: number) => String(n).padStart(2, '0');
  return `${two(at.getHours())}:${two(at.getMinutes())}:${two(at.getSeconds())}`;
}

/**
 * Maps a store slice onto sb-async's inputs, preserving the v13 refetch rule.
 *
 * dashboard.store.ts records it: a refetch failure keeps the previous data
 * on screen, because replacing nine live numbers with an error panel over one
 * failed poll is worse than showing slightly stale numbers next to a warning.
 * Binding [error]="store.error()" straight through would break that on every
 * screen at once, so the mapping lives here and every call site uses it.
 *
 *   nothing on screen + error   -> error      ("there is nothing to show, and why")
 *   data on screen    + error   -> stale      ("these numbers stopped updating": data stays, Retry bar)
 *   nothing on screen + loading -> loading    (skeleton under the top bar)
 *   data on screen    + loading -> refreshing (data stays; a 12px spinner and the chip)
 * asOf is the payload's PRICE time (opts.priceTime), never the fetch time.
 */
export function asyncInputs<T>(
  source: AsyncSource<T>,
  opts: { isEmpty: (data: T) => boolean; priceTime?: (data: T) => string | null },
): AsyncInputs {
  const data = source.data();
  const error = source.error();
  const loading = source.loading();
  if (data === null) {
    return { loading, error: loading ? null : error, empty: false, refreshing: false, stale: false, asOf: null };
  }
  return {
    loading: false,
    error: null,
    empty: opts.isEmpty(data),
    refreshing: loading,
    stale: error !== null,
    asOf: priceClock(opts.priceTime?.(data) ?? null),
  };
}
