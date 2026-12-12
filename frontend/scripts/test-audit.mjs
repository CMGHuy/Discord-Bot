#!/usr/bin/env node
/**
 * v268 frontend test audit (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md §1):
 *
 *   node frontend/scripts/test-audit.mjs [--repo <dir>]
 *
 * Reads every frontend/src/**\/*.spec.ts under <repo> (default: this script's repo), buckets
 * PARAM, CONTRACT and RETIRED-DEAD, drops protected and [keep] ids (tests/.audit-keep.toml)
 * and writes <repo>/.test-audit/frontend-analysis.json and frontend-report.md. Read-only on
 * every test; exit 2 on a usage error or a keep file that does not parse.
 */
import { mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  applyKeep, exportedNames, fileImports, findContract, findDead, findParam, parseKeepToml, renderReport,
  resolveImport, specRecords,
} from './test-audit-lib.mjs';

function parseArgs(argv) {
  if (argv.length === 0) return resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
  if (argv.length === 2 && argv[0] === '--repo') return resolve(argv[1]);
  throw new Error('usage: node frontend/scripts/test-audit.mjs [--repo <dir>]');
}

function specFiles(repo) {
  const root = join(repo, 'frontend', 'src');
  return readdirSync(root, { recursive: true })
    .map((p) => `frontend/src/${p.split(sep).join('/')}`)
    .filter((p) => p.endsWith('.spec.ts') && !p.includes('/node_modules/'))
    .sort();
}

function audit(repo, keep) {
  const io = {
    read: (p) => readFileSync(join(repo, p), 'utf8'),
    exists: (p) => statSync(join(repo, p), { throwIfNoEntry: false })?.isFile() ?? false,
  };
  const files = specFiles(repo);
  const records = [];
  const imports = {};
  for (const file of files) {
    const source = io.read(file);
    records.push(...specRecords(file, source));
    imports[file] = fileImports(file, source)
      .map((e) => ({ ...e, resolved: resolveImport(file, e.specifier, io.exists) }))
      .filter((e) => e.resolved !== undefined);
  }
  const cache = new Map();
  const resolveExports = (p) => {
    if (!cache.has(p)) cache.set(p, p.endsWith('.ts') ? exportedNames(p, io) : null);
    return cache.get(p);
  };
  const found = [...findDead(records, imports, resolveExports), ...findParam(records), ...findContract(records)];
  return { specFiles: files.length, tests: records.length, candidates: applyKeep(found, keep) };
}

let repo;
let keep;
try {
  repo = parseArgs(process.argv.slice(2));
  keep = parseKeepToml(readFileSync(join(repo, 'tests', '.audit-keep.toml'), 'utf8'));
} catch (err) {
  console.error(err.message);
  process.exit(2);
}
const analysis = audit(repo, keep);
const out = join(repo, '.test-audit');
mkdirSync(out, { recursive: true });
writeFileSync(join(out, 'frontend-analysis.json'), `${JSON.stringify(analysis, null, 2)}\n`);
writeFileSync(join(out, 'frontend-report.md'), renderReport(analysis));
const removable = analysis.candidates.reduce((n, c) => n + c.removable, 0);
console.log(`frontend audit: ${analysis.specFiles} spec files, ${analysis.tests} tests, `
  + `${analysis.candidates.length} candidates (${removable} removable) -> .test-audit/frontend-report.md`);
