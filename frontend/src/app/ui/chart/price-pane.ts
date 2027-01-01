import {
  AutoscaleInfo,
  CandlestickSeries,
  HistogramSeries,
  IChartApi,
  ISeriesApi,
} from 'lightweight-charts';

import { ChartLevels } from '../../api/models';
import { ChartPalette, candleTimeScale } from './chart-theme';
import { paneAutoscale } from './indicator-panes';
import { planLevelPrices } from './plan-lines';

/**
 * The price pane's two series — candles and the volume histogram.
 *
 * Framework-free and separate from `TradeChart` so that anything drawing this
 * chart builds the same pane. That is not hypothetical: SR40's comparison
 * harness reproduced these options by hand, and when the autoscale provider
 * below was added to the component the harness silently kept the old
 * behaviour — the same "second implementation" failure the whole phase is
 * arranged to prevent, in miniature.
 */

/** The price pane's share of the chart height. `IndicatorPanes` gives each of
 *  its own panes 2, so a full stack is 6:2:2. */
export const PRICE_STRETCH = 6;

/** The volume histogram's own price scale. An overlay scale rather than the
 *  price scale: volume in shares and price in dollars on one axis makes the
 *  candles a flat line. */
const VOLUME_SCALE = 'volume';

export interface PricePane {
  candles: ISeriesApi<'Candlestick'>;
  volume: ISeriesApi<'Histogram'>;
}

function priceSeriesColors(palette: ChartPalette) {
  return {
    candles: {
      upColor: palette.up,
      downColor: palette.down,
      // Bodies, borders and wicks share their side's colour: a candle is one
      // object, and outlining it in a third colour only adds edges to read.
      borderUpColor: palette.up,
      borderDownColor: palette.down,
      wickUpColor: palette.up,
      wickDownColor: palette.down,
    },
    volume: { color: palette.volume },
  };
}

/** Re-colours an existing pane after a theme flip (spec v225): the same
 *  colours `createPricePane` gave it, read from a fresh palette. */
export function applyPricePanePalette(pane: PricePane, palette: ChartPalette): void {
  const colors = priceSeriesColors(palette);
  pane.candles.applyOptions(colors.candles);
  pane.volume.applyOptions(colors.volume);
}

/** Every price the price pane must keep in view: the plan levels plus the
 *  far edges of the MFE/MAE boxes (v255 §1.3: a gap MAE box is never clipped). */
export function pricePaneReferences(levels: ChartLevels | null, extra: readonly number[]): number[] {
  return [...planLevelPrices(levels), ...extra.filter((p) => Number.isFinite(p))];
}

/**
 * @param levels a getter, not a value — the library asks the autoscale
 *   provider on every frame and the plan changes with the trade.
 * @param extra a getter for the same reason: the MFE/MAE box prices.
 */
export function createPricePane(
  chart: IChartApi,
  palette: ChartPalette,
  levels: () => ChartLevels | null,
  paneIndex = 0,
  extra: () => readonly number[] = () => [],
): PricePane {
  chart.panes()[paneIndex]?.setStretchFactor(PRICE_STRETCH);

  chart.applyOptions({ timeScale: candleTimeScale() });
  const candles = chart.addSeries(
    CandlestickSeries,
    {
      ...priceSeriesColors(palette).candles,
      // The plan levels are price LINES, which take no part in autoscale — so a
      // target above the frame's high draws off the top of the pane, correct
      // and invisible. SR40's walk against the PNG is what found it: matplotlib
      // widens its ylim to include the levels, so without this the two
      // renderers disagree about the one thing this phase keeps identical.
      // Same helper the oscillator panes use for their thresholds.
      autoscaleInfoProvider: (base: () => AutoscaleInfo | null) =>
        paneAutoscale(base(), pricePaneReferences(levels(), extra())),
    },
    paneIndex,
  );
  // Room at the bottom for the volume histogram to sit under the candles rather
  // than through them. The volume's own margins do the other half.
  candles.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: 0.26 } });

  const volume = chart.addSeries(
    HistogramSeries,
    {
      // One colour for every bar, not green-up/red-down (see `volume` in
      // `priceSeriesColors`). Under the token
      // palette a hue carries a MEANING — `--pos` is profit, `--neg` is loss —
      // and volume has no valence: a heavy down day is information, not a loss.
      ...priceSeriesColors(palette).volume,
      priceFormat: { type: 'volume' },
      priceScaleId: VOLUME_SCALE,
      // The volume axis is never read as a number — the bars are read against
      // each other — and a second set of tick labels on the price pane would
      // cost more than it tells.
      lastValueVisible: false,
      priceLineVisible: false,
    },
    paneIndex,
  );
  volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });

  return { candles, volume };
}
