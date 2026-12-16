import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/api-error';
import { LOAD_FAILED, RATE_LIMITED, loadErrorMessage, mailtoHref, safeHttpsUrl, telHref } from './credit-links';

describe('safeHttpsUrl (spec v274 B6: hrefs re-checked in the component)', () => {
  it.each([
    ['https://github.com/ada', 'https://github.com/ada'],
    ['  https://example.com/a?b=c#d  ', 'https://example.com/a?b=c#d'],
  ])('keeps %j as %j', (url, expected) => {
    expect(safeHttpsUrl(url)).toBe(expected);
  });

  it.each([
    'http://example.com',
    'javascript:alert(1)',
    'JAVASCRIPT:alert(1)',
    'data:text/html,hi',
    'HTTPS://example.com',
    'https://',
    '//example.com',
    'example.com',
    '',
  ])('refuses %j', (url) => {
    expect(safeHttpsUrl(url)).toBeNull();
  });
});

describe('contact hrefs', () => {
  it('builds a mailto link from the trimmed address', () => {
    expect(mailtoHref(' ada@example.com ')).toBe('mailto:ada@example.com');
  });

  it('dials digits and a leading plus only', () => {
    expect(telHref('+49 (151) 123-45')).toBe('tel:+4915112345');
    expect(telHref('030 1234')).toBe('tel:0301234');
  });
});

describe('loadErrorMessage (spec v274 B2 states)', () => {
  it('says nothing when there is no error', () => {
    expect(loadErrorMessage(null)).toBeNull();
  });

  it('names the request budget on a 429, by status or by code', () => {
    expect(loadErrorMessage(new ApiError('rate_limited', 429, 'slow down'))).toBe(RATE_LIMITED);
    expect(loadErrorMessage(new ApiError('unavailable', 429, 'x'))).toBe(RATE_LIMITED);
    expect(RATE_LIMITED).toBe('Too many requests — try again in a minute');
  });

  it('says the page could not load for every other failure', () => {
    for (const error of [
      new ApiError('unavailable', 0, 'unreachable'),
      new ApiError('unavailable', 502, 'html'),
      new ApiError('not_found', 404, 'gone'),
    ]) {
      expect(loadErrorMessage(error)).toBe(LOAD_FAILED);
    }
    expect(LOAD_FAILED).toBe("Couldn't load this page");
  });
});
