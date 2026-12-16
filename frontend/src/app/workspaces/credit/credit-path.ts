/** v275 (spec v274 B1): the one page an anonymous visitor may see. */
export const CREDIT_PATH = '/credit';

/**
 * True when a URL's path is the Credit page: `/credit`, with or without a
 * trailing slash, whatever its query or fragment. `App` reads it from
 * Angular's `Location` (base href already stripped) and the router's URL,
 * both of which start with '/'.
 */
export function isCreditPath(url: string): boolean {
  const path = url.split(/[?#]/)[0];
  return path === CREDIT_PATH || path === `${CREDIT_PATH}/`;
}
