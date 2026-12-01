import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

import { PageSpec } from './data-table/data-table.types';
import { ALL_PER_PAGE, PER_PAGE_OPTIONS } from './table-prefs';

@Component({
  selector: 'sb-pagination',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!navOnly() || pageCount() > 1) {
    <div class="bar">
      @if (!navOnly()) {
        <span class="range num">{{ rangeLabel() }}</span>
      }
      @if (showPerPage() && !navOnly()) {
        <label class="per-page"><span class="sb-label">Rows</span><select aria-label="Rows per page" (change)="onPerPage($any($event.target).value)">
          @for (option of perPageOptions; track option) {
            <option [value]="option" [selected]="option === selectedPerPage()">{{ perPageLabel(option) }}</option>
          }
        </select></label>
      }
      @if (pageCount() > 1) {
        <div class="nav" role="group" aria-label="Pagination">
          <button type="button" class="edge" aria-label="First page" [disabled]="pagination().page <= 1" (click)="jump(1)">⏮</button>
          <button type="button" aria-label="Previous page" [disabled]="pagination().page <= 1" (click)="goTo(-1)"><span aria-hidden="true">‹</span><span class="word"> Previous</span></button>
          <label class="of"><span class="word">Page</span><input class="jump num" type="number" inputmode="numeric" aria-label="Page number" min="1" [max]="pageCount()" [value]="pagination().page" (change)="onJump($any($event.target).value)" /><span class="total num">/ {{ pageCount() }}</span></label>
          <button type="button" aria-label="Next page" [disabled]="pagination().page >= pageCount()" (click)="goTo(1)"><span class="word">Next </span><span aria-hidden="true">›</span></button>
          <button type="button" class="edge" aria-label="Last page" [disabled]="pagination().page >= pageCount()" (click)="jump(pageCount())">⏭</button>
        </div>
      }
    </div>
    @if (announce()) { <span class="sr-only" role="status" aria-live="polite">{{ announcement() }}</span> }
    }
  `,
  styleUrl: './pagination.component.scss',
})
export class PaginationComponent {
  readonly pagination = input.required<PageSpec>();
  readonly pageChange = output<number>();
  readonly showPerPage = input(false);
  readonly perPageChange = output<number>();
  readonly announce = input(false);
  readonly navOnly = input(false);
  /** What the user picked, when the pager's own `perPage` is not it -- a
   *  server-paged "All" comes back as the API's 200-row cap. */
  readonly perPageChoice = input<number | null>(null);
  protected readonly selectedPerPage = computed(() => this.perPageChoice() ?? this.pagination().perPage);
  protected readonly perPageOptions = PER_PAGE_OPTIONS;
  protected readonly allPerPage = ALL_PER_PAGE;
  protected onPerPage(value: string): void { this.perPageChange.emit(Number(value)); }
  protected perPageLabel(value: number): string { return value === ALL_PER_PAGE ? 'All' : String(value); }
  protected readonly pageCount = computed(() => { const { total, perPage } = this.pagination(); return perPage <= 0 ? 1 : Math.max(1, Math.ceil(total / perPage)); });
  protected readonly rangeLabel = computed(() => { const { total, page, perPage } = this.pagination(); if (this.pageCount() <= 1) return `${total} ${total === 1 ? 'row' : 'rows'}`; const first = (page - 1) * perPage + 1; const last = Math.min(page * perPage, total); const capped = this.perPageChoice() === ALL_PER_PAGE && total > perPage ? ' (capped)' : ''; return `${first}–${last} of ${total}${capped}`; });
  protected readonly announcement = computed(() => `Page ${this.pagination().page} of ${this.pageCount()}, showing ${this.rangeLabel()}`);
  protected jump(target: number): void { const clamped = Math.min(Math.max(1, Math.trunc(target) || 1), this.pageCount()); if (clamped !== this.pagination().page) this.pageChange.emit(clamped); }
  protected onJump(value: string): void { this.jump(Number(value)); }
  protected goTo(delta: number): void { this.jump(this.pagination().page + delta); }
}
