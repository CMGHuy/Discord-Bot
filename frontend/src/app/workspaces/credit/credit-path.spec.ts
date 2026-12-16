import { describe, expect, it } from 'vitest';

import { CREDIT_PATH, isCreditPath } from './credit-path';

describe('isCreditPath (v275, spec v274 B1)', () => {
  it('names the page path', () => {
    expect(CREDIT_PATH).toBe('/credit');
  });

  it.each(['/credit', '/credit/', '/credit?ref=cv', '/credit#contact', '/credit/?a=1#b'])('is true for %j', (url) => {
    expect(isCreditPath(url)).toBe(true);
  });

  it.each(['', '/', '/credits', '/credit/edit', '/app/credit', '/system', '/dashboard?next=/credit', 'credit'])(
    'is false for %j', (url) => {
      expect(isCreditPath(url)).toBe(false);
    },
  );
});
