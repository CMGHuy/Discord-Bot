import { RthCfArm, RthCfDecisive, RthCfPayload } from '../../../api/models';

const arm = (over: Partial<RthCfArm> = {}): RthCfArm => ({
  n: 3, filled: 2, exp_r: 0.4 / 3, win_rate: 0.5, dollars: 40, worst_r: -1.6, max_dd_r: 1.6, ...over,
});
const NONE: RthCfArm = { n: 0, filled: 0, exp_r: null, win_rate: null, dollars: 0, worst_r: null, max_dd_r: null };
const PENDING: RthCfDecisive = {
  n: 1, n_required: 100, eligible: 1, seed: 42, resamples: 10_000, mean_diff: null,
  ci_low: null, ci_high: null, weeks: null, window: null, verdict: 'pending',
};
const ONE = (live: Partial<RthCfArm>, cf: Partial<RthCfArm>) =>
  ({ n: 1, live: arm({ n: 1, ...live }), cf: arm({ n: 1, ...cf }) });

/** Three complete pairs (V267-26's arm test), one filled overnight. The
 *  session splits arrive out of trading-day order on purpose. */
export const RTH_CF_FIXTURE: RthCfPayload = {
  summary: {
    n: 3, unpriced: 1,
    live: arm(),
    cf: arm({ filled: 3, exp_r: 0.73 / 3, win_rate: 2 / 3, dollars: 73, worst_r: -1.07, max_dd_r: 1.07 }),
    population: { n: 2, live: arm({ n: 2, filled: 1, exp_r: -0.8, win_rate: 0, dollars: -160 }),
                  cf: arm({ n: 2, filled: 2, exp_r: -0.235, win_rate: 0.5, dollars: -47, worst_r: -1.07, max_dd_r: 1.07 }) },
    by_fill_session: {
      unfilled: ONE({ filled: 0, exp_r: 0, win_rate: null, dollars: 0, worst_r: null, max_dd_r: null },
                    { filled: 1, exp_r: 0.6, win_rate: 1, dollars: 60, worst_r: 0.6, max_dd_r: 0 }),
      regular: ONE({ filled: 1, exp_r: 2, win_rate: 1, dollars: 200, worst_r: 2, max_dd_r: 0 },
                   { filled: 1, exp_r: 1.2, win_rate: 1, dollars: 120, worst_r: 1.2, max_dd_r: 0 }),
      overnight: ONE({ filled: 1, exp_r: -1.6, win_rate: 0, dollars: -160 },
                     { filled: 1, exp_r: -1.07, win_rate: 0, dollars: -107, worst_r: -1.07, max_dd_r: 1.07 }),
    },
    by_exit_session: {},
  },
  decisive: PENDING,
  pending: 1, sampled: 0,
};

/** Before the first counterfactual closes: the tab's empty state. */
export const RTH_CF_EMPTY: RthCfPayload = {
  summary: { n: 0, unpriced: 0, live: NONE, cf: NONE, population: { n: 0, live: NONE, cf: NONE },
             by_fill_session: {}, by_exit_session: {} },
  decisive: { ...PENDING, n: 0, eligible: 0 },
  pending: 2, sampled: 0,
};

/** The one-shot verdict read: 23h worse, CI wholly below zero. */
export const RTH_CF_DECIDED: RthCfPayload = {
  ...RTH_CF_FIXTURE,
  decisive: { n: 100, n_required: 100, eligible: 112, seed: 42, resamples: 10_000, mean_diff: -0.46,
              ci_low: -0.71, ci_high: -0.2, weeks: 14,
              window: { first: '2026-12-09T21:30:00+00:00', last: '2027-03-12T21:00:00+00:00' }, verdict: 'off' },
};
