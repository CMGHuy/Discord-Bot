import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import type { OrderLine } from '../../api/models';
import { num, pct } from '../../ui/format';
import { Panel } from '../../ui/layout';
import { orderLineRows, orderWording, pctFrom, Tone } from './trade-figures';
import { PAPER_LINE } from './why/levels-block';

export interface PlanFigures {
  direction: string | null; status: string; entryType: string | null;
  trigger: number | null; entry: number | null; riskStop: number | null;
  stopLoss: number | null; workingStop: number | null; target1: number | null;
  target2: number | null; acceptance: number | null; riskReward: number | null;
  riskPerShare: number | null; rewardPerShare: number | null;
  orderLine: OrderLine | null;
}
export interface PlanRow {
  level: string; price: number | null; pctFromEntry: number | null; tone: Tone; note: string | null;
}
export const GAP_NOTE = 'A gap through the trigger fills at the open, not at entry.';

function workingStopDiffers(f: PlanFigures): boolean {
  return f.workingStop !== null && f.riskStop !== null && f.workingStop !== f.riskStop;
}
export function gapNoteApplies(f: PlanFigures): boolean {
  return f.trigger !== null && f.trigger !== f.entry;
}
export function planRows(f: PlanFigures): PlanRow[] {
  const row = (level: string, price: number | null, tone: Tone = null, note: string | null = null): PlanRow =>
    ({ level, price, pctFromEntry: level === 'Entry' ? null : pctFrom(f.entry, price), tone, note });
  const rows = [row('Order', null, null, orderWording(f.entryType, f.direction, f.trigger ?? f.entry))];
  if (gapNoteApplies(f)) rows.push(row('Trigger', f.trigger));
  rows.push(row('Entry', f.entry), row('Stop', f.riskStop ?? f.stopLoss, 'neg'));
  if (workingStopDiffers(f)) rows.push(row('Working stop', f.workingStop, null, `(was ${num(f.riskStop)})`));
  rows.push(row('Target 1', f.target1, 'pos'));
  if (f.target2 !== null) rows.push(row('Target 2', f.target2, 'pos'));
  if (f.acceptance !== null) rows.push(row('Acceptance', f.acceptance));
  return rows;
}
export function restingStopLine(f: PlanFigures): string | null {
  if (!['ACTIVE', 'PARTIAL'].includes(f.status) || !workingStopDiffers(f)) return null;
  return `Move your resting stop to ${num(f.workingStop)}`;
}
export function rrLine(f: PlanFigures): string | null {
  if (f.riskReward === null) return null;
  const ratio = `R:R ${num(f.riskReward)}`;
  return f.riskPerShare !== null && f.rewardPerShare !== null
    ? `${ratio} · risk ${num(f.riskPerShare)} / reward ${num(f.rewardPerShare)} per share` : ratio;
}
/** v267: the order line under the levels, or nothing for a row without one. */
export function orderNotes(f: PlanFigures): string[] {
  return f.orderLine ? orderLineRows(f.orderLine) : [];
}

@Component({
  selector: 'sb-trade-plan-card', imports: [Panel], changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <sb-panel heading="Plan">
      <div class="table-scroll">
        <table class="levels">
          <thead><tr><th scope="col">Level</th><th scope="col">Price</th><th scope="col">% from entry</th></tr></thead>
          <tbody>
            @for (row of rows(); track row.level) {
              <tr [attr.data-level]="row.level">
                <th scope="row">{{ row.level }}</th>
                <td class="num price" [class.pos]="row.tone === 'pos'" [class.neg]="row.tone === 'neg'">
                  @if (row.level === 'Order') { {{ row.note }} } @else {
                    {{ fmt(row.price) }} @if (row.note) { <span class="muted">{{ row.note }}</span> }
                  }
                </td>
                <td class="num from">@if (row.pctFromEntry !== null) { {{ fmtPct(row.pctFromEntry) }} }</td>
              </tr>
            }
          </tbody>
        </table>
      </div>
      @if (orders().length) {
        <div class="order-line" data-testid="order-line">
          @for (line of orders(); track $index) { <p>{{ line }}</p> }
        </div>
      }
      @if (resting(); as line) { <p class="resting-stop">{{ line }}</p> }
      @if (ratio(); as line) { <p class="rr-line">{{ line }}</p> }
      @if (gap()) { <p class="gap-line muted">{{ gapNote }}</p> }
      <p class="paper-line muted">{{ paperLine }}</p>
    </sb-panel>
  `,
  styleUrl: './plan-card.component.scss',
})
export class PlanCard {
  readonly figures = input.required<PlanFigures>();
  protected readonly rows = computed(() => planRows(this.figures()));
  protected readonly resting = computed(() => restingStopLine(this.figures()));
  protected readonly ratio = computed(() => rrLine(this.figures()));
  protected readonly orders = computed(() => orderNotes(this.figures()));
  protected readonly gap = computed(() => this.figures().orderLine === null && gapNoteApplies(this.figures()));
  protected readonly fmt = num;
  protected readonly fmtPct = pct;
  protected readonly paperLine = PAPER_LINE;
  protected readonly gapNote = GAP_NOTE;
}
