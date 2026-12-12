#!/usr/bin/env node
/**
 * v268 frontend safety gate (one batch = one commit), run from the worktree root:
 *
 *   node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json
 *   node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json \
 *        --files <touched source or spec files...> [--promote]
 *
 * Each command runs the whole `ng test --coverage` once, about 7 min (a 60 s start timeout is
 * retried twice), with the spec files in the same order every time.
 * compare prints GATE PASS / GATE FAIL; --promote writes the after-run over --before on a pass,
 * so the next batch gates against it. Exit 0 pass, 1 fail or red run, 2 usage error or no Angular CLI.
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  clearOrderCache, collectSnapshot, coverageFile, evaluate, ngCoverageInvocation, parseGateArgs,
} from './test-audit-gate-lib.mjs';

const FRONTEND = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = resolve(FRONTEND, '..');
const RESULTS = join(REPO, '.test-audit', 'frontend-vitest.json');

const readJson = (path) => (existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : null);

/** One `ng test --coverage`; both output files are removed first so a stale one is never read. */
function runOnce() {
  rmSync(coverageFile(FRONTEND), { force: true });
  rmSync(RESULTS, { force: true });
  clearOrderCache(FRONTEND);
  mkdirSync(dirname(RESULTS), { recursive: true });
  const { command, args, cwd } = ngCoverageInvocation(FRONTEND, process.execPath, RESULTS);
  const res = spawnSync(command, args, { cwd, encoding: 'utf8', maxBuffer: 512 * 1024 * 1024 });
  if (res.error) throw res.error;
  process.stdout.write(res.stdout ?? '');
  process.stderr.write(res.stderr ?? '');
  return {
    status: res.status,
    output: `${res.stdout}${res.stderr}`,
    coverage: readJson(coverageFile(FRONTEND)),
    report: readJson(RESULTS),
  };
}

const takeSnapshot = () => collectSnapshot(runOnce, REPO, console.error);
const writeSnap = (path, snap) => writeFileSync(resolve(path), `${JSON.stringify(snap)}\n`);

function snapshot({ out }) {
  const snap = takeSnapshot();
  mkdirSync(dirname(resolve(out)), { recursive: true });
  writeSnap(out, snap);
  console.log(`snapshot: ${Object.keys(snap.coverage).length} files, ${snap.tests.passed} passed, `
    + `${snap.tests.skipped} skipped -> ${out}`);
  return 0;
}

function compare({ before, files, promote }) {
  const prior = JSON.parse(readFileSync(resolve(before), 'utf8'));
  const after = takeSnapshot();
  const verdict = evaluate(prior, after, files);
  verdict.messages.forEach((m) => console.log(m));
  if (!verdict.ok) {
    console.log('GATE FAIL');
    return 1;
  }
  if (promote) writeSnap(before, after);
  console.log(`GATE PASS (${files.length} file(s)${promote ? ', promoted' : ''})`);
  return 0;
}

let opts;
try {
  opts = parseGateArgs(process.argv.slice(2));
} catch (err) {
  console.error(err.message);
  process.exit(2);
}
const ngJs = ngCoverageInvocation(FRONTEND, process.execPath, RESULTS).args[0];
if (!existsSync(ngJs)) {
  console.error(`no Angular CLI at ${ngJs} -- run npm --prefix frontend ci`);
  process.exit(2);
}
try {
  process.exit(opts.command === 'snapshot' ? snapshot(opts) : compare(opts));
} catch (err) {
  console.error(`GATE FAIL: ${err.message}`);
  process.exit(1);
}
