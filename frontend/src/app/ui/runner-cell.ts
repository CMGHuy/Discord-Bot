import { TradeRow } from '../api/models';
import { pct, share } from './format';
import { bankedLegPct } from './plan-cell';

/**
 * v177 -- which Plan cell a trades row gets, decided in one place.
 *
 * The Dashboard's positions table and the Trades page render the same
 * `TradeRow` through an identical `#planCell` template, so they must give
 * the same answer; both call this. The gate is keyed on `row.status`: the
 * TP1-leg row of a still-PARTIAL plan is a CLOSED row that keeps
 * `bar_kind: 'trailing'` (for its leg icon), and it must keep today's cell.
 */
export interface RunnerCellInputs {
  planTp1: number | null;
  planStop: number | null;
  trailBest: number | null;
  trailBestPct: number | null;
  trailExitPct: number | null;
  runnerExit: number | null;
  runnerExitPct: number | null;
  runnerExitReason: string | null;
}

/** Every input null: the cell renders exactly as it did before v177. */
export const NO_RUNNER_CELL: RunnerCellInputs = Object.freeze({
  planTp1: null,
  planStop: null,
  trailBest: null,
  trailBestPct: null,
  trailExitPct: null,
  runnerExit: null,
  runnerExitPct: null,
  runnerExitReason: null,
});

export function runnerCellInputs(row: TradeRow): RunnerCellInputs {
  if (row.status === 'PARTIAL' && row.bar_kind === 'trailing' && row.tp1 != null) {
    return {
      ...NO_RUNNER_CELL,
      planTp1: row.tp1,
      planStop: row.risk_stop ?? null,
      // Same fallback as the backend's percentages: the TP1 fill until a
      // tick has recorded a best price.
      trailBest: row.runner_best ?? row.banked_exit_price ?? null,
      trailBestPct: row.best_pnl_pct ?? null,
      trailExitPct: row.stop_pnl_pct ?? null,
    };
  }
  // A leg row of a scaled-out plan keeps its OWN target (TP1 for leg 1, TP2
  // for leg 2); the runner's exit would put the same figure in both rows, and
  // the cell's closed icon already shows where each leg actually exited.
  const isLegRow = (row.leg_total ?? 1) > 1;
  if (row.status === 'CLOSED' && row.runner_exit_price != null && !isLegRow) {
    return {
      ...NO_RUNNER_CELL,
      runnerExit: row.runner_exit_price,
      runnerExitPct: bankedLegPct(row.entry, row.runner_exit_price, row.direction),
      runnerExitReason: row.runner_exit_reason ?? null,
    };
  }
  return NO_RUNNER_CELL;
}

/** The level the cell's target slot shows: a runner with no TP2 shows the banked fill. */
function shownTarget(row: TradeRow): number | null {
  return row.target ?? (row.target_is_banked_tp1 ? row.banked_exit_price : null);
}

/** The Plan cell's two distances from the entry (or the trigger), "10.0% - 5.0%", for the row's detail now that the
 *  table cell prints prices only. Same figures as `PlanCell`; null when neither level can be measured. */
export function rowPlanMoves(row: TradeRow): string | null {
  const base = row.entry ?? row.trigger_price;
  const move = (level: number | null): number | null =>
    !base || level === null ? null : Math.abs(((level - base) / base) * 100);
  const runner = runnerCellInputs(row);
  const planned = runner.planTp1 !== null;
  const rise = move(planned ? runner.planTp1 : shownTarget(row));
  const drop = move(planned ? runner.planStop : row.stop_loss);
  const riseText = runner.runnerExit !== null ? pct(runner.runnerExitPct, 1) : share(rise, 1);
  return rise === null && drop === null ? null : `${riseText} - ${share(drop, 1)}`;
}
