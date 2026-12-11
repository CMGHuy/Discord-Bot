// node --test frontend/scripts/test-audit-gate-lib.test.mjs
// v268 frontend gate, the pure half (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
// §1 "Frontend mirror", §3 safety gate). The ng test half (test-audit-gate.mjs) is proven by a real run.
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { describe, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  START_RETRIES, clearOrderCache, collectSnapshot, coveredArcs, coveredLines, evaluate, isStartTimeout, lostArcs,
  lostLines, ngCoverageInvocation, normalizeCoverage, parseGateArgs, runProblems, sourceFor, testCounts,
} from './test-audit-gate-lib.mjs';

const SRC = 'frontend/src/app/ui/pager.ts';
const OTHER = 'frontend/src/app/other.ts';

/** One istanbul file entry: statement k starts on lines[k] and ran hits[k] times. */
function fileCov(lines, hits) {
  const statementMap = {};
  const s = {};
  lines.forEach((line, k) => {
    statementMap[k] = { start: { line, column: 0 }, end: { line, column: 9 } };
    s[k] = hits[k];
  });
  return { path: SRC, statementMap, s, fnMap: {}, f: {}, branchMap: {}, b: {} };
}
/** The same entry with one two-armed `if` on `line`; arms[i] is how often arm i ran. */
function branched(line, arms) {
  const loc = { start: { line, column: 2 }, end: { line, column: 40 } };
  return { ...fileCov([line], [1]), branchMap: { 0: { type: 'if', loc, locations: [loc, loc] } }, b: { 0: arms } };
}
function snap(cov, tests = { passed: 5, failed: 0, skipped: 1 }) {
  return { coverage: cov, tests };
}
const REPORT = {
  success: true, numPassedTests: 5, numFailedTests: 0, numPendingTests: 1, numTodoTests: 0, numFailedTestSuites: 0,
};

describe('coverage', () => {
  test('normalizeCoverage keys entries by repo-relative POSIX path', () => {
    const repo = join('/', 'wt');
    const norm = normalizeCoverage({ [join(repo, 'frontend', 'src', 'app', 'ui', 'pager.ts')]: fileCov([1], [1]) }, repo);
    assert.deepEqual(Object.keys(norm), [SRC]);
  });
  test('coveredLines keeps the start lines of statements that ran', () => {
    assert.deepEqual([...coveredLines(fileCov([3, 4, 4, 9], [1, 0, 2, 0]))].sort((a, b) => a - b), [3, 4]);
  });
  test('lostLines reports lines covered before and not after, only for the listed files', () => {
    const before = { [SRC]: fileCov([3, 4, 9], [1, 1, 1]), [OTHER]: fileCov([1], [1]) };
    const after = { [SRC]: fileCov([3, 4, 9], [1, 0, 1]), [OTHER]: fileCov([1], [0]) };
    assert.deepEqual(lostLines(before, after, [SRC]), { [SRC]: [4] });
    assert.deepEqual(lostLines(before, before, [SRC]), {});
  });
  test('a file missing from the after-run loses every line it had', () => {
    assert.deepEqual(lostLines({ [SRC]: fileCov([2, 7], [1, 1]) }, {}, [SRC]), { [SRC]: [2, 7] });
  });
  test('coveredArcs names each branch arm that ran by position, not by id', () => {
    assert.deepEqual([...coveredArcs(branched(6, [2, 0]))], ['6:2 if#0']);
    assert.deepEqual([...coveredArcs(fileCov([1], [1]))], []);
  });
  test('lostArcs reports an arm that stopped running while its line stayed covered', () => {
    const before = { [SRC]: branched(6, [1, 1]) };
    const after = { [SRC]: branched(6, [2, 0]) };
    assert.deepEqual(lostLines(before, after, [SRC]), {});
    assert.deepEqual(lostArcs(before, after, [SRC]), { [SRC]: ['6:2 if#1'] });
  });
});

describe('evaluate', () => {
  const cov = { [SRC]: fileCov([3, 4], [1, 1]) };
  test('the same coverage and counts pass', () => {
    assert.deepEqual(evaluate(snap(cov), snap(cov), [SRC]), { ok: true, lost: {}, messages: [] });
  });
  test('a lost line, a skip rise, a red after-run and an unknown file each fail', () => {
    const lost = evaluate(snap(cov), snap({ [SRC]: fileCov([3, 4], [1, 0]) }), [SRC]);
    assert.equal(lost.ok, false);
    assert.deepEqual(lost.messages, [`lost ${SRC}: lines 4`]);
    const skips = evaluate(snap(cov), snap(cov, { passed: 4, failed: 0, skipped: 2 }), [SRC]);
    assert.deepEqual(skips.messages, ['skipped rose 1 -> 2']);
    const red = evaluate(snap(cov), snap(cov, { passed: 4, failed: 1, skipped: 1 }), [SRC]);
    assert.deepEqual(red.messages, ['after-run has 1 failed test(s)']);
    const typo = evaluate(snap(cov), snap(cov), ['frontend/src/app/ui/nope.ts']);
    assert.deepEqual(typo.messages, ['frontend/src/app/ui/nope.ts has no coverage in the before-run (typo, or no test loads it)']);
  });
  test('a lost branch arm fails', () => {
    const res = evaluate(snap({ [SRC]: branched(6, [1, 1]) }), snap({ [SRC]: branched(6, [1, 0]) }), [SRC]);
    assert.deepEqual(res.messages, [`lost ${SRC}: arcs 6:2 if#1`]);
  });
  test('drift in a source file outside --files does not fail (the gate compares only the listed files)', () => {
    const before = snap({ ...cov, [OTHER]: fileCov([8], [1]) });
    const res = evaluate(before, snap(cov), [SRC]);
    assert.deepEqual(res, { ok: true, lost: {}, messages: [] });
  });
  test('a loss in a listed file still fails when other files are untouched', () => {
    const before = snap({ ...cov, [OTHER]: fileCov([8], [1]) });
    const res = evaluate(before, snap({ [SRC]: fileCov([3, 4], [1, 0]), [OTHER]: fileCov([8], [0]) }), [SRC]);
    assert.deepEqual(res.messages, [`lost ${SRC}: lines 4`]);
  });
  test('a listed file with no covered line in the before-run cannot pass', () => {
    const idle = { [SRC]: fileCov([3], [0]) };
    const res = evaluate(snap(idle), snap(idle), [SRC]);
    assert.equal(res.ok, false);
    assert.match(res.messages[0], /has no coverage in the before-run/);
  });
  test('fewer skips pass (a retired skip-guarded test lowers the count)', () => {
    assert.equal(evaluate(snap(cov), snap(cov, { passed: 5, failed: 0, skipped: 0 }), [SRC]).ok, true);
  });
});

describe('clearOrderCache', () => {
  test('removes only the Vitest results cache, so every run orders the spec files the same way', () => {
    const frontend = mkdtempSync(join(tmpdir(), 'gate-'));
    const vitest = join(frontend, '.angular', 'cache', '21.2.21', 'frontend', 'vitest', 'abc');
    const other = join(frontend, '.angular', 'cache', '21.2.21', 'frontend', 'results.json');
    mkdirSync(vitest, { recursive: true });
    writeFileSync(join(vitest, 'results.json'), '{}');
    writeFileSync(other, '{}');
    clearOrderCache(frontend);
    assert.equal(existsSync(join(vitest, 'results.json')), false);
    assert.equal(existsSync(other), true);
    rmSync(frontend, { recursive: true, force: true });
  });
  test('a checkout with no cache yet is fine', () => {
    assert.doesNotThrow(() => clearOrderCache(join(tmpdir(), 'gate-none-such')));
  });
});

describe('runProblems', () => {
  const cov = { [SRC]: fileCov([3], [1]) };
  test('a green, collected run has none', () => {
    assert.deepEqual(runProblems({ status: 0, coverage: cov, report: REPORT }), []);
  });
  test('a non-zero or signalled exit is red even when every counted test passed', () => {
    assert.deepEqual(runProblems({ status: 1, coverage: cov, report: REPORT }), ['ng test exited 1']);
    assert.deepEqual(runProblems({ status: null, coverage: cov, report: REPORT }), ['ng test exited null']);
  });
  test('a spec file that failed to load is red', () => {
    const report = { ...REPORT, success: false, numFailedTestSuites: 1 };
    assert.deepEqual(runProblems({ status: 0, coverage: cov, report }),
      ['the report is not successful', '1 test suite(s) failed']);
  });
  test('missing coverage or results is a failure', () => {
    assert.deepEqual(runProblems({ status: 0, coverage: null, report: REPORT }), ['no coverage was written']);
    assert.deepEqual(runProblems({ status: 0, coverage: cov, report: null }), ['no test results were written']);
  });
  test('coverage with nothing executed, or no passed test, was not collected', () => {
    const none = ['coverage has no executed statement'];
    assert.deepEqual(runProblems({ status: 0, coverage: {}, report: REPORT }), none);
    assert.deepEqual(runProblems({ status: 0, coverage: { [SRC]: fileCov([3], [0]) }, report: REPORT }), none);
    assert.deepEqual(runProblems({ status: 0, coverage: cov, report: { ...REPORT, numPassedTests: 0 } }), ['no test passed']);
  });
});

describe('collectSnapshot', () => {
  const repo = join('/', 'wt');
  const raw = { [join(repo, 'frontend', 'src', 'app', 'ui', 'pager.ts')]: fileCov([1], [1]) };
  const green = { status: 0, output: '', coverage: raw, report: REPORT };
  const timeout = { status: 1, output: 'Timeout waiting for worker to respond', coverage: null, report: null };
  /** A runOnce that plays the given results in order and counts its calls. */
  function runner(...results) {
    const run = () => results[run.calls++];
    run.calls = 0;
    return run;
  }
  const quiet = () => {};

  test('a green run becomes a snapshot with repo-relative keys', () => {
    assert.deepEqual(collectSnapshot(runner(green), repo, quiet),
      { coverage: { [SRC]: fileCov([1], [1]) }, tests: { passed: 5, failed: 0, skipped: 1 } });
  });
  test('a start timeout is re-run, at most twice', () => {
    const recovers = runner(timeout, timeout, green);
    assert.equal(collectSnapshot(recovers, repo, quiet).tests.passed, 5);
    assert.equal(recovers.calls, 3);
    const never = runner(timeout, timeout, timeout, green);
    assert.throws(() => collectSnapshot(never, repo, quiet), /ng test exited 1/);
    assert.equal(never.calls, 3);
  });
  test('any other red run throws at once', () => {
    const red = runner({ ...green, status: 1, output: '1 failed' }, green);
    assert.throws(() => collectSnapshot(red, repo, quiet), /ng test exited 1/);
    assert.equal(red.calls, 1);
  });
});

describe('run helpers', () => {
  test('sourceFor maps a spec to its source sibling and keeps a source path', () => {
    assert.equal(sourceFor('frontend/src/app/ui/pager.spec.ts'), SRC);
    assert.equal(sourceFor('frontend\\src\\app\\ui\\pager.ts'), SRC);
  });
  test('testCounts reads the Vitest JSON reporter; todo counts as skipped', () => {
    assert.deepEqual(testCounts({ numPassedTests: 7, numFailedTests: 1, numPendingTests: 2, numTodoTests: 1 }),
      { passed: 7, failed: 1, skipped: 3 });
  });
  test('the 60 s start timeout is recognised and retried at most twice', () => {
    assert.ok(isStartTimeout('[vitest-pool-runner]: Timeout waiting for worker to respond'));
    assert.ok(!isStartTimeout('1 failed'));
    assert.equal(START_RETRIES, 2);
  });
  test('the gate config raises the test timeout for coverage runs only', () => {
    const cfg = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'vitest.gate.config.ts'), 'utf8');
    assert.match(cfg, /testTimeout:\s*30_?000/);
    assert.match(cfg, /from '\.\/vitest\.config'/);
  });
  test('ngCoverageInvocation runs ng test once with json coverage and the JSON reporter first', () => {
    const inv = ngCoverageInvocation(join('/', 'wt', 'frontend'), 'node', '/out/r.json');
    assert.equal(inv.cwd, join('/', 'wt', 'frontend'));
    assert.deepEqual(inv.args.slice(1), ['test', '--watch=false', '--coverage', '--coverage-reporters=json',
      '--reporters=json', '--reporters=default', '--output-file=/out/r.json', '--runner-config=vitest.gate.config.ts']);
    assert.match(inv.args[0], /@angular[\\/]cli[\\/]bin[\\/]ng\.js$/);
  });
});

describe('parseGateArgs', () => {
  test('snapshot needs --out', () => {
    assert.deepEqual(parseGateArgs(['snapshot', '--out', 'b.json']), { command: 'snapshot', out: 'b.json' });
    assert.throws(() => parseGateArgs(['snapshot']), /--out/);
  });
  test('compare takes --before, a --files list (specs mapped to sources) and --promote', () => {
    assert.deepEqual(parseGateArgs(['compare', '--before', 'b.json', '--files', 'frontend/src/app/ui/pager.spec.ts',
      'frontend/src/app/x.ts', '--promote']),
    { command: 'compare', before: 'b.json', files: [SRC, 'frontend/src/app/x.ts'], promote: true });
    assert.throws(() => parseGateArgs(['compare', '--before', 'b.json']), /--files/);
  });
  test('an unknown command or flag is a usage error', () => {
    assert.throws(() => parseGateArgs([]), /usage/);
    assert.throws(() => parseGateArgs(['snapshot', '--out', 'b', '--nope']), /unknown flag --nope/);
  });
  test('the CLI exits 2 on a usage error without starting ng test', () => {
    const cli = join(dirname(fileURLToPath(import.meta.url)), 'test-audit-gate.mjs');
    assert.equal(spawnSync(process.execPath, [cli, 'compare'], { encoding: 'utf8' }).status, 2);
  });
});
