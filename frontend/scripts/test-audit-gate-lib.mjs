/**
 * v268 frontend safety gate, the pure half (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
 * §1 "Frontend mirror", §3). Vitest v8 coverage is per run, so the gate is a whole-run diff: every
 * statement line and branch arm covered before the batch, in any source file, must still be covered
 * after it, the skipped count must not rise, and every run must be green and actually collected.
 */
import { existsSync, readdirSync, rmSync } from 'node:fs';
import { join, relative, sep } from 'node:path';

export const START_TIMEOUT_TEXT = 'Timeout waiting for worker';
export const START_RETRIES = 2;
export const USAGE = 'usage: node frontend/scripts/test-audit-gate.mjs snapshot --out <file>'
  + ' | compare --before <file> --files <src...> [--promote]';

export function normalizeCoverage(cov, repo) {
  const out = {};
  for (const [key, entry] of Object.entries(cov)) out[relative(repo, key).split(sep).join('/')] = entry;
  return out;
}

export function coveredLines(fileCov) {
  const lines = new Set();
  for (const [id, hits] of Object.entries(fileCov.s)) if (hits > 0) lines.add(fileCov.statementMap[id].start.line);
  return lines;
}

/** Covered branch arms as "line:column type#arm": istanbul's ids are not stable keys, positions are. */
export function coveredArcs(fileCov) {
  const arcs = new Set();
  for (const [id, arms] of Object.entries(fileCov.b)) {
    const { loc, type } = fileCov.branchMap[id];
    arms.forEach((hits, arm) => {
      if (hits > 0) arcs.add(`${loc.start.line}:${loc.start.column} ${type}#${arm}`);
    });
  }
  return arcs;
}

/** What `covered` held per file before and no longer holds after, for the listed files. */
function lostBy(covered, before, after, files) {
  const out = {};
  for (const file of files) {
    if (!before[file]) continue;
    const still = after[file] ? covered(after[file]) : new Set();
    const lost = [...covered(before[file])].filter((item) => !still.has(item));
    if (lost.length) out[file] = lost.sort((a, b) => String(a).localeCompare(String(b), 'en', { numeric: true }));
  }
  return out;
}

export const lostLines = (before, after, files) => lostBy(coveredLines, before, after, files);
export const lostArcs = (before, after, files) => lostBy(coveredArcs, before, after, files);

const isTestCode = (file) => file.endsWith('.spec.ts') || file.startsWith('frontend/src/testing/');

/** The touched files plus every other source file of the before-run: a deleted spec may have covered any. */
export function comparedFiles(before, files) {
  return [...new Set([...files, ...Object.keys(before).filter((file) => !isTestCode(file))])];
}

function coverageMessages(before, after, files) {
  const compared = comparedFiles(before, files);
  const lost = lostLines(before, after, compared);
  const messages = files.filter((f) => !before[f] || coveredLines(before[f]).size === 0)
    .map((f) => `${f} has no coverage in the before-run (typo, or no test loads it)`);
  for (const [file, lines] of Object.entries(lost)) messages.push(`lost ${file}: lines ${lines.join(', ')}`);
  for (const [file, arcs] of Object.entries(lostArcs(before, after, compared))) {
    messages.push(`lost ${file}: arcs ${arcs.join(', ')}`);
  }
  return { lost, messages };
}

export function evaluate(before, after, files) {
  const { lost, messages } = coverageMessages(before.coverage, after.coverage, files);
  if (after.tests.skipped > before.tests.skipped) messages.push(`skipped rose ${before.tests.skipped} -> ${after.tests.skipped}`);
  if (after.tests.failed > 0) messages.push(`after-run has ${after.tests.failed} failed test(s)`);
  return { ok: messages.length === 0, lost, messages };
}

export function sourceFor(path) {
  const posixPath = path.replaceAll('\\', '/');
  return posixPath.endsWith('.spec.ts') ? `${posixPath.slice(0, -'.spec.ts'.length)}.ts` : posixPath;
}

export function testCounts(report) {
  return {
    passed: report.numPassedTests ?? 0,
    failed: report.numFailedTests ?? 0,
    skipped: (report.numPendingTests ?? 0) + (report.numTodoTests ?? 0),
  };
}

function reportProblems(report) {
  if (!report) return ['no test results were written'];
  const { passed, failed } = testCounts(report);
  const suites = report.numFailedTestSuites ?? 0;
  return [
    report.success !== true && 'the report is not successful',
    failed > 0 && `${failed} test(s) failed`,
    suites > 0 && `${suites} test suite(s) failed`,
    passed === 0 && 'no test passed',
  ].filter(Boolean);
}

function collectionProblems(coverage) {
  if (!coverage) return ['no coverage was written'];
  const ran = Object.values(coverage).some((entry) => coveredLines(entry).size > 0);
  return ran ? [] : ['coverage has no executed statement'];
}

/** Why a run cannot be gated on. Vitest can exit non-zero with every counted test green. */
export function runProblems({ status, coverage, report }) {
  const exit = status === 0 ? [] : [`ng test exited ${status}`];
  return [...exit, ...collectionProblems(coverage), ...reportProblems(report)];
}

export const isStartTimeout = (text) => text.includes(START_TIMEOUT_TEXT);

/** One gateable `{coverage, tests}` from runOnce() -> {status, output, coverage, report}; throws otherwise. */
export function collectSnapshot(runOnce, repo, log) {
  let run = runOnce();
  for (let retry = 0; retry < START_RETRIES && run.status !== 0 && isStartTimeout(run.output); retry += 1) {
    log('ng test start timeout: re-running');
    run = runOnce();
  }
  const problems = runProblems(run);
  if (problems.length) throw new Error(`the run cannot be gated: ${problems.join('; ')}`);
  return { coverage: normalizeCoverage(run.coverage, repo), tests: testCounts(run.report) };
}

export function coverageFile(frontend) {
  return join(frontend, 'coverage', 'frontend', 'coverage-final.json');
}

/**
 * Delete Vitest's results cache. Spec files share module state (`isolate: false`) and are ordered by
 * the last run's durations, so coverage moved between runs of the same tree; without the cache the
 * order is by file size, the same every time.
 */
export function clearOrderCache(frontend) {
  const root = join(frontend, '.angular', 'cache');
  if (!existsSync(root)) return;
  for (const entry of readdirSync(root, { recursive: true })) {
    const parts = entry.split(sep);
    if (parts.includes('vitest') && parts.at(-1) === 'results.json') rmSync(join(root, entry), { force: true });
  }
}

export function ngCoverageInvocation(frontend, execPath, jsonOut) {
  return {
    command: execPath,
    args: [join(frontend, 'node_modules', '@angular', 'cli', 'bin', 'ng.js'), 'test', '--watch=false', '--coverage',
      '--coverage-reporters=json', '--reporters=json', '--reporters=default', `--output-file=${jsonOut}`],
    cwd: frontend,
  };
}

const VALUE_FLAGS = { '--out': 'out', '--before': 'before' };

function readFlags(argv, opts) {
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token in VALUE_FLAGS && argv[i + 1] && !argv[i + 1].startsWith('--')) {
      opts[VALUE_FLAGS[token]] = argv[(i += 1)];
    } else if (token === '--files') {
      while (argv[i + 1] && !argv[i + 1].startsWith('--')) opts.files.push(sourceFor(argv[(i += 1)]));
    } else if (token === '--promote') {
      opts.promote = true;
    } else {
      throw new Error(`unknown flag ${token}\n${USAGE}`);
    }
  }
}

export function parseGateArgs(argv) {
  const [command, ...rest] = argv;
  if (command !== 'snapshot' && command !== 'compare') throw new Error(USAGE);
  const opts = { files: [], promote: false };
  readFlags(rest, opts);
  if (command === 'snapshot') {
    if (!opts.out) throw new Error(`snapshot needs --out <file>\n${USAGE}`);
    return { command, out: opts.out };
  }
  if (!opts.before || !opts.files.length) throw new Error(`compare needs --before <file> and --files <src...>\n${USAGE}`);
  return { command, before: opts.before, files: opts.files, promote: opts.promote };
}
