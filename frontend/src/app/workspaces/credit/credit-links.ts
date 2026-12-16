import { ApiError } from '../../api/api-error';

/* v275 (spec v274 B2, B6): the Credit page's hrefs and state copy. The server
 * already refused any link that is not https://; the page checks again before
 * binding an href, so a value that reached the table some other way can never
 * become a javascript: or data: link. */

export const LOAD_FAILED = "Couldn't load this page";
export const RATE_LIMITED = 'Too many requests — try again in a minute';

/** The trimmed URL when it is an https:// address with a host, else null. */
export function safeHttpsUrl(url: string): string | null {
  const trimmed = url.trim();
  if (!trimmed.startsWith('https://')) return null;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'https:' && parsed.hostname !== '' ? trimmed : null;
  } catch {
    return null;
  }
}

export function mailtoHref(email: string): string {
  return `mailto:${email.trim()}`;
}

/** Digits and a leading plus: what a dialler reads; the display keeps the
 *  spaces and brackets the admin typed. */
export function telHref(phone: string): string {
  const plus = phone.trim().startsWith('+') ? '+' : '';
  return `tel:${plus}${phone.replace(/[^0-9]/g, '')}`;
}

/** The page's error copy: a 429 (the request budget v272 will add; the copy is
 *  ready before it) by name, anything else as one "couldn't load". Null when
 *  there is no error. */
export function loadErrorMessage(error: ApiError | null): string | null {
  if (error === null) return null;
  return error.status === 429 || error.code === 'rate_limited' ? RATE_LIMITED : LOAD_FAILED;
}
