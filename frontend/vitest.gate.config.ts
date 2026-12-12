import { defineConfig, mergeConfig } from 'vitest/config';
import base from './vitest.config';

/* Runner config for the v268 test-audit gate only (frontend/scripts/test-audit-gate.mjs passes it as
 * `--runner-config`). v8 coverage slows every spec, and the default 5000 ms test timeout then fails
 * the slow ones; normal `ng test` runs keep vitest.config.ts untouched. */
export default mergeConfig(base, defineConfig({ test: { testTimeout: 30_000 } }));
