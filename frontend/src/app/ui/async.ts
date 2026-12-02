import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';

import { FreshRequestService } from '../api/fresh-request.service';
import { EmptyStateComponent } from './empty-state';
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
 * the page. `shape` picks the outline (a table by default, a panel, a
 * single figure, or a row of stat tiles); thin bars shimmer under a 3px top
 * bar (sb-load-bar) to mark it as loading (spec v253 §3); under OS reduced
 * motion the bars rest as a static tint and the bar as a still strip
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
  imports: [EmptyStateComponent, LoadBar],
  host: { '[attr.aria-busy]': 'loading() ? "true" : null' },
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
      <sb-empty-state [title]="emptyTitle()" [hint]="emptyHint()" [reason]="emptyReason()" />
    } @else {
      @if (staleAsOf(); as at) {
        <span class="stale-badge">as of {{ at }}</span>
      }
      <div class="content" [class.stale]="staleAsOf() !== null">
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
  /** 'HH:MM', or null when the data is fresh. */
  readonly staleAsOf = input<string | null>(null);
  readonly skeletonRows = input(6);
  readonly skeletonCols = input(4);
  /** The placeholder's outline while loading (v168 §3 #4). */
  readonly shape = input<SkeletonShape>('table');
  /** The skeleton's size (v253 §3). A key left unset falls back to
   *  skeletonRows / skeletonCols until V253-8 deletes them. */
  readonly size = input<SkeletonSize>({});

  protected readonly sized = computed(() => {
    const size = this.size();
    return skeletonSize(this.shape(), {
      rows: size.rows ?? this.skeletonRows(),
      cols: size.cols ?? this.skeletonCols(),
      n: size.n,
    });
  });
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
  staleAsOf: string | null;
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
 *   nothing on screen + error   -> error   ("there is nothing to show, and why")
 *   data on screen    + error   -> stale   ("these numbers stopped updating")
 *   nothing on screen + loading -> loading (skeleton)
 *   data on screen    + loading -> neither (a background refresh must not blank
 *                                           a screen the reader is reading)
 */
export function asyncInputs<T>(
  source: AsyncSource<T>,
  opts: { isEmpty: (data: T) => boolean; now?: () => Date },
): AsyncInputs {
  const data = source.data();
  const error = source.error();
  const has = data !== null;

  if (!has) {
    return {
      loading: source.loading(),
      error: source.loading() ? null : error,
      empty: false,
      staleAsOf: null,
    };
  }

  const clock = opts.now ?? (() => new Date());
  const stamp = clock();
  const staleAsOf = error
    ? `${String(stamp.getHours()).padStart(2, '0')}:${String(stamp.getMinutes()).padStart(2, '0')}`
    : null;

  return { loading: false, error: null, empty: opts.isEmpty(data), staleAsOf };
}
