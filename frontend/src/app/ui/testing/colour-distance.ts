/**
 * OKLab colour distance, the metric of every colour gate in this repo
 * (spec v80 D2; v277 §1.2). Test-only. One formula, shared by the chart
 * series gate (chart-palette.spec.ts) and the valence gate
 * (contrast.spec.ts), and the TypeScript twin of
 * tests/charts/test_chart_theme.py's `delta_e`: both report the dataviz
 * validator's normal-vision dE (OKLab Euclidean x 100), not CIE76.
 */

/** sRGB `#rrggbb` -> OKLab `[L, a, b]`. */
export function oklab(hex: string): [number, number, number] {
  const to = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  const r = to(parseInt(hex.slice(1, 3), 16) / 255);
  const g = to(parseInt(hex.slice(3, 5), 16) / 255);
  const b = to(parseInt(hex.slice(5, 7), 16) / 255);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

/** OKLab distance x100, the validator's scale. */
export function deltaE(a: string, b: string): number {
  const [l1, a1, b1] = oklab(a);
  const [l2, a2, b2] = oklab(b);
  return 100 * Math.hypot(l1 - l2, a1 - a2, b1 - b2);
}
