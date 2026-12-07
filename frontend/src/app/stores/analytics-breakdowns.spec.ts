import { describe, expect, it } from 'vitest';

import { ApiError } from '../api/api-error';
import { AnalyticsByDimension, AnalyticsByDimensions, isDimensionError } from '../api/models';
import { ATTRIBUTION_FIXED_DIMS, attributionDims, breakdownFailure, breakdownPatch } from './analytics-breakdowns';

const SCOPE = { from: null, to: null, ledger: 'main' as const, strategy: null, horizon: null, direction: null };
const body = (n: number): AnalyticsByDimension => ({ rows: [], as_of: null, min_cell_n: 20, scope: SCOPE, n });
const failed = { error: { code: 'dimension_failed', message: 'KeyError: dow' } };

describe('Attribution breakdowns (v249)', () => {
  it('asks for the grouped dimension first, then the fixed three', () => {
    expect(ATTRIBUTION_FIXED_DIMS).toEqual(['horizon', 'direction', 'dow']);
    expect(attributionDims('strategy')).toEqual(['strategy', 'horizon', 'direction', 'dow']);
  });

  it('collapses the grouped dimension into the fixed three when they coincide', () => {
    expect(attributionDims('dow')).toEqual(['dow', 'horizon', 'direction']);
    expect(attributionDims('horizon')).toEqual(['horizon', 'direction', 'dow']);
  });

  it('tells an error block from a body', () => {
    expect(isDimensionError(failed)).toBe(true);
    expect(isDimensionError(body(1))).toBe(false);
  });

  it('maps every block to its bar list and clears each error', () => {
    const all: AnalyticsByDimensions = { blocks: { strategy: body(1), horizon: body(2), direction: body(3), dow: body(4) } };
    expect(breakdownPatch(all, 'strategy')).toEqual({
      byDimension: body(1), byDimensionError: null,
      byHorizon: body(2), byHorizonError: null,
      byDirection: body(3), byDirectionError: null,
      byDow: body(4), byDowError: null,
    });
  });

  it("sets only a failed block's error and leaves its data untouched -- never an empty list", () => {
    const patch = breakdownPatch({ blocks: { strategy: body(1), horizon: body(2), direction: body(3), dow: failed } }, 'strategy');
    expect(patch.byDowError).toBe('KeyError: dow');
    expect('byDow' in patch).toBe(false);
    expect(patch.byHorizon).toEqual(body(2));
    expect(patch.byHorizonError).toBeNull();
  });

  it('treats a block missing from the body as that panel failing', () => {
    const patch = breakdownPatch({ blocks: { strategy: body(1), horizon: body(2), dow: body(4) } }, 'strategy');
    expect(patch.byDirectionError).toBe('The response carried no direction breakdown.');
    expect('byDirection' in patch).toBe(false);
  });

  it('feeds one block to both panels when the grouped dimension is a fixed one', () => {
    const patch = breakdownPatch({ blocks: { horizon: body(2), direction: body(3), dow: body(4) } }, 'horizon');
    expect(patch.byDimension).toEqual(body(2));
    expect(patch.byHorizon).toEqual(body(2));
  });

  it('fails all four bar lists when the request fails, worded like every panel error', () => {
    expect(breakdownFailure(new ApiError('unavailable', 503, 'Service Unavailable'))).toEqual({
      byDimensionError: 'The admin is not responding.', byHorizonError: 'The admin is not responding.',
      byDirectionError: 'The admin is not responding.', byDowError: 'The admin is not responding.',
    });
    expect(breakdownFailure(new ApiError('dimension_failed', 500, 'every dimension failed')).byDowError)
      .toBe('every dimension failed');
  });
});
