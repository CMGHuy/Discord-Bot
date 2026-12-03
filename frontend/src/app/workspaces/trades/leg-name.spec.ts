import { describe, expect, it } from 'vitest';

import { componentCss, ruleBody } from '../../ui/testing/component-css';

describe('sb-leg-name touch layout (v253 audit)', () => {
  const css = componentCss('app/workspaces/trades/leg-name.ts');
  const touchName = () => {
    // the touch block is the only `.name` rule that sets a min-height
    const body = ruleBody(css, '.name');
    return body;
  };

  it('keeps the 44px touch target and the bottom-aligned text', () => {
    expect(touchName()).toContain('min-height: var(--control-h)');
    expect(touchName()).toContain('align-items: flex-end');
  });

  it('adds no block padding under the text: it lifted the cell ink 2px above the row middle', () => {
    expect(touchName()).not.toMatch(/padding-block/);
    expect(touchName()).not.toMatch(/padding-bottom/);
  });
});
