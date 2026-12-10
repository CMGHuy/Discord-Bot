/**
 * v268 frontend test audit, the pure half: spec records, shape hash, PARAM and CONTRACT
 * (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md §1 "Frontend mirror").
 * Mirrors scripts/dev/testaudit/{shapes,buckets}.py over the TypeScript AST. The only I/O is
 * exportedNames' default disk reader; test-audit.mjs reads everything else. DUP and SUBSUMED
 * are out of scope for the frontend (Vitest coverage is per run, not per test).
 */
import { createHash } from 'node:crypto';
import { readFileSync, statSync } from 'node:fs';
import { posix } from 'node:path';
import ts from 'typescript';

export const MERGE_BUCKETS = Object.freeze(['PARAM', 'CONTRACT']);
export const CONTRACT_MIN_OWNERS = 3;
const TEST_ROOTS = new Set(['it', 'test', 'fit', 'xit']);
const SUITE_ROOTS = new Set(['describe', 'fdescribe', 'xdescribe']);
const KEEP_TABLES = ['protected', 'keep', 'renamed'];
const MOCK_CALLS = new Set(['mock', 'doMock']);
const LITERAL = '<lit>';
const LITERAL_KINDS = new Set([
  ts.SyntaxKind.StringLiteral, ts.SyntaxKind.NumericLiteral, ts.SyntaxKind.BigIntLiteral,
  ts.SyntaxKind.NoSubstitutionTemplateLiteral, ts.SyntaxKind.TemplateExpression,
  ts.SyntaxKind.RegularExpressionLiteral, ts.SyntaxKind.TrueKeyword, ts.SyntaxKind.FalseKeyword,
  ts.SyntaxKind.NullKeyword,
]);

// ---- keep list (the TOML subset tests/.audit-keep.toml promises) ----

function stripComment(line) {
  let quoted = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '\\' && quoted) i += 1;
    else if (ch === '"') quoted = !quoted;
    else if (ch === '#' && !quoted) return line.slice(0, i);
  }
  return line;
}

const unescape = (s) => s.replace(/\\(["\\])/g, '$1');

export function parseKeepToml(text) {
  const out = { protected: {}, keep: {}, renamed: {} };
  let table = null;
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = stripComment(raw).trim();
    if (!line) return;
    const header = /^\[([A-Za-z_-]+)\]$/.exec(line);
    if (header) {
      if (!KEEP_TABLES.includes(header[1])) throw new Error(`line ${i + 1}: unknown table [${header[1]}]`);
      table = header[1];
      return;
    }
    const pair = /^"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"$/.exec(line);
    if (!pair || table === null) throw new Error(`line ${i + 1}: expected "key" = "value" inside a table`);
    out[table][unescape(pair[1])] = unescape(pair[2]);
  });
  return out;
}

// ---- spec records ----

export function parseSource(file, source) {
  return ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
}

export function lineOf(sf, node) {
  return sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
}

function calleeRoot(expr) {
  let node = expr;
  while (ts.isPropertyAccessExpression(node) || ts.isCallExpression(node)) node = node.expression;
  return ts.isIdentifier(node) ? node.text : null;
}

function classifyCall(node) {
  const fn = node.arguments[1];
  if (!fn || !(ts.isArrowFunction(fn) || ts.isFunctionExpression(fn))) return null;
  const root = calleeRoot(node.expression);
  if (TEST_ROOTS.has(root)) return { kind: 'test', fn };
  if (SUITE_ROOTS.has(root)) return { kind: 'suite', fn };
  return null;
}

function titleOf(call, sf) {
  const arg = call.arguments[0];
  if (ts.isStringLiteral(arg) || ts.isNoSubstitutionTemplateLiteral(arg)) return arg.text;
  return arg.getText(sf);
}

function repoImports(file, sf) {
  const dir = posix.dirname(file);
  const found = new Set();
  for (const stmt of sf.statements) {
    if (!ts.isImportDeclaration(stmt)) continue;
    const spec = stmt.moduleSpecifier.text;
    if (spec.startsWith('.')) found.add(posix.normalize(posix.join(dir, spec)));
  }
  return [...found].sort();
}

export function specRecords(file, source) {
  const sf = parseSource(file, source);
  const imports = repoImports(file, sf);
  const records = [];
  const visit = (node, path) => {
    const call = ts.isCallExpression(node) ? classifyCall(node) : null;
    if (call?.kind === 'test') {
      records.push({ file, title: titleOf(node, sf), describePath: path, line: lineOf(sf, node),
        shape: shapeHash(call.fn), imports });
      return;
    }
    const next = call?.kind === 'suite' ? [...path, titleOf(node, sf)] : path;
    ts.forEachChild(node, (child) => visit(child, next));
  };
  visit(sf, []);
  return records;
}

export function recordId(record) {
  return `${record.file}::${[...record.describePath, record.title].join(' > ')}`;
}

// ---- shape hash ----

function bindingNames(name, out) {
  if (ts.isIdentifier(name)) {
    out.push(name.text);
    return;
  }
  for (const el of name.elements) if (!ts.isOmittedExpression(el)) bindingNames(el.name, out);
}

function collectLocals(root) {
  const names = [];
  const walk = (node) => {
    if (ts.isVariableDeclaration(node)) bindingNames(node.name, names);
    else if (ts.isParameter(node) && node.parent !== root) bindingNames(node.name, names);
    else if ((ts.isFunctionDeclaration(node) || ts.isClassDeclaration(node)) && node.name) names.push(node.name.text);
    ts.forEachChild(node, walk);
  };
  ts.forEachChild(root, walk);
  const locals = new Map();
  for (const name of names) if (!locals.has(name)) locals.set(name, `_v${locals.size}`);
  return locals;
}

function isLiteral(node) {
  if (LITERAL_KINDS.has(node.kind)) return true;
  return ts.isPrefixUnaryExpression(node) && ts.isNumericLiteral(node.operand)
    && (node.operator === ts.SyntaxKind.MinusToken || node.operator === ts.SyntaxKind.PlusToken);
}

function isMemberName(node) {
  const parent = node.parent;
  if (parent && ts.isBindingElement(parent) && parent.propertyName === node) return true;
  if (!parent || parent.name !== node) return false;
  return ts.isPropertyAccessExpression(parent) || ts.isPropertyAssignment(parent)
    || ts.isMethodDeclaration(parent) || ts.isPropertyDeclaration(parent);
}

/** `{width}`: one identifier that is both a property name and a binding or value. */
function isShorthandName(node) {
  const parent = node.parent;
  if (!parent || parent.name !== node) return false;
  if (ts.isShorthandPropertyAssignment(parent)) return true;
  return ts.isBindingElement(parent) && ts.isObjectBindingPattern(parent.parent)
    && !parent.propertyName && !parent.dotDotDotToken;
}

/** A unary operator is a field of the node, not a child, so the walk would miss it. */
function nodeTag(node) {
  const unary = ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node);
  return unary ? `k${node.kind}:${node.operator}(` : `k${node.kind}(`;
}

function emit(node, locals, out) {
  if (isLiteral(node)) {
    out.push(LITERAL);
    return;
  }
  if (ts.isIdentifier(node) || ts.isPrivateIdentifier(node)) {
    if (isShorthandName(node)) out.push(node.text);
    out.push(isMemberName(node) ? node.text : (locals.get(node.text) ?? node.text));
    return;
  }
  out.push(nodeTag(node));
  ts.forEachChild(node, (child) => emit(child, locals, out));
  out.push(')');
}

/** Normalised AST of a test function: literals and locally bound names abstracted; called
 *  names, property names, parameter names and imported names kept (backend shapes.py rule). */
export function shapeHash(node) {
  const out = [];
  emit(node, collectLocals(node), out);
  return createHash('sha1').update(out.join(' ')).digest('hex').slice(0, 12);
}

// ---- buckets ----

export function removableCount(bucket, n) {
  return MERGE_BUCKETS.includes(bucket) ? n - 1 : n;
}

export function sortCandidates(cands) {
  return [...cands].sort((a, b) => b.removable - a.removable || (a.ids[0] < b.ids[0] ? -1 : 1));
}

const owner = (r) => `${r.file}::${r.describePath[0] ?? ''}`;

function groupBy(records, keyOf) {
  const groups = new Map();
  for (const r of records) {
    const key = keyOf(r);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  return groups;
}

function candidate(bucket, members, detail) {
  const ids = members.map(recordId).sort();
  const files = [...new Set(members.map((r) => r.file))].sort();
  return { bucket, file: files[0], ids, removable: removableCount(bucket, ids.length), detail };
}

/** Same shape in >= 2 tests and < CONTRACT_MIN_OWNERS owners (file + outer describe). */
export function findParam(records) {
  const out = [];
  for (const [shape, members] of groupBy(records, (r) => r.shape)) {
    if (members.length < 2 || new Set(members.map(owner)).size >= CONTRACT_MIN_OWNERS) continue;
    const files = [...new Set(members.map((r) => r.file))].sort().join(', ');
    out.push(candidate('PARAM', members, `shape ${shape} in ${files}`));
  }
  return sortCandidates(out);
}

function sharedImport(members) {
  const [first, ...rest] = members.map((r) => new Set(r.imports));
  return [...first].some((imp) => rest.every((set) => set.has(imp)));
}

function contractGroups(records) {
  return [
    ...[...groupBy(records, (r) => r.shape)].map(([k, m]) => [`shape ${k}`, m, false]),
    ...[...groupBy(records, (r) => r.title)].map(([k, m]) => [`title "${k}"`, m, true]),
  ];
}

/** One shape, or one title sharing a repo import, across >= CONTRACT_MIN_OWNERS owners. */
export function findContract(records) {
  const out = [];
  const claimed = new Set();
  for (const [label, members, needsImport] of contractGroups(records)) {
    const owners = new Set(members.map(owner)).size;
    if (owners < CONTRACT_MIN_OWNERS || (needsImport && !sharedImport(members))) continue;
    const ids = members.map(recordId);
    if (ids.every((id) => claimed.has(id))) continue;
    ids.forEach((id) => claimed.add(id));
    out.push(candidate('CONTRACT', members, `${label} across ${owners} files/describes`));
  }
  return sortCandidates(out);
}

// ---- keep list matching (mirror of scripts/dev/testaudit/protect.py::key_matches) ----

export function keyMatches(id, key) {
  if (id === key) return true;
  if (key.includes('::')) return id.startsWith(`${key} > `) || id.startsWith(`${key}::`);
  return id.startsWith(key);
}

export function exclusionReason(id, keep) {
  for (const table of ['protected', 'keep']) {
    for (const [key, reason] of Object.entries(keep[table])) if (keyMatches(id, key)) return `${table}: ${reason}`;
  }
  return null;
}

/** Drop protected and [keep] ids; a candidate below its floor (2 merge, 1 otherwise) is dropped. */
export function applyKeep(candidates, keep) {
  const out = [];
  for (const cand of candidates) {
    const ids = cand.ids.filter((id) => exclusionReason(id, keep) === null);
    const floor = MERGE_BUCKETS.includes(cand.bucket) ? 2 : 1;
    if (ids.length >= floor) out.push({ ...cand, ids, removable: removableCount(cand.bucket, ids.length) });
  }
  return sortCandidates(out);
}

// ---- imports and exports (RETIRED-DEAD) ----

const isFile = (p) => statSync(p, { throwIfNoEntry: false })?.isFile() ?? false;
const DISK = Object.freeze({ read: (p) => readFileSync(p, 'utf8'), exists: isFile });

function importEntry(sf, decl) {
  const clause = decl.importClause;
  const bindings = clause?.namedBindings;
  const names = clause?.name ? ['default'] : [];
  let checkNames = Boolean(clause);
  if (bindings && ts.isNamespaceImport(bindings)) checkNames = false;
  else if (bindings) for (const el of bindings.elements) names.push((el.propertyName ?? el.name).text);
  return { specifier: decl.moduleSpecifier.text, names, checkNames, line: lineOf(sf, decl) };
}

function isModuleCall(expr) {
  if (expr.kind === ts.SyntaxKind.ImportKeyword) return true;
  return ts.isPropertyAccessExpression(expr) && ts.isIdentifier(expr.expression) && expr.expression.text === 'vi'
    && MOCK_CALLS.has(expr.name.text);
}

/** The relative module named by `import()`, `vi.mock` or `vi.doMock`: only its existence is checked. */
function callEntry(sf, node) {
  if (!ts.isCallExpression(node) || !isModuleCall(node.expression)) return null;
  const arg = node.arguments[0];
  if (!arg || !ts.isStringLiteralLike(arg) || !arg.text.startsWith('.')) return null;
  return { specifier: arg.text, names: [], checkNames: false, line: lineOf(sf, node) };
}

function callImports(sf) {
  const found = [];
  const walk = (node) => {
    const entry = callEntry(sf, node);
    if (entry) found.push(entry);
    ts.forEachChild(node, walk);
  };
  walk(sf);
  return found;
}

export function fileImports(file, source) {
  const sf = parseSource(file, source);
  const declared = sf.statements.filter(ts.isImportDeclaration).map((decl) => importEntry(sf, decl));
  return [...declared, ...callImports(sf)];
}

/** Repo path of a relative import (`.ts`, `/index.ts`, exact file); null if gone; undefined for a package. */
export function resolveImport(fromFile, specifier, exists) {
  if (!specifier.startsWith('.')) return undefined;
  const base = posix.normalize(posix.join(posix.dirname(fromFile), specifier));
  return [`${base}.ts`, `${base}/index.ts`, base].find((p) => exists(p)) ?? null;
}

function declarationNames(stmt) {
  const mods = ts.canHaveModifiers(stmt) ? (ts.getModifiers(stmt) ?? []) : [];
  if (!mods.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)) return [];
  if (mods.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)) return ['default'];
  if (ts.isVariableStatement(stmt)) {
    const out = [];
    for (const decl of stmt.declarationList.declarations) bindingNames(decl.name, out);
    return out;
  }
  return stmt.name && ts.isIdentifier(stmt.name) ? [stmt.name.text] : [];
}

function reExportNames(stmt, file, io, seen) {
  const clause = stmt.exportClause;
  if (clause && ts.isNamedExports(clause)) return clause.elements.map((el) => el.name.text);
  if (clause) return [clause.name.text];
  const target = resolveImport(file, stmt.moduleSpecifier.text, io.exists);
  if (!target?.endsWith('.ts')) return null;
  const inner = exportedNames(target, io, seen);
  return inner === null ? null : [...inner].filter((n) => n !== 'default');
}

function statementExports(stmt, file, io, seen) {
  if (ts.isExportAssignment(stmt)) return ['default'];
  if (ts.isExportDeclaration(stmt)) return reExportNames(stmt, file, io, seen);
  return declarationNames(stmt);
}

export function exportedNames(file, io = DISK, seen = new Set()) {
  if (seen.has(file)) return new Set();
  seen.add(file);
  const names = new Set();
  for (const stmt of parseSource(file, io.read(file)).statements) {
    const got = statementExports(stmt, file, io, seen);
    if (got === null) return null;
    got.forEach((n) => names.add(n));
  }
  return names;
}

function missingFor(entry, resolveExports) {
  if (entry.resolved === null) return [`${entry.specifier} (module gone)`];
  if (!entry.checkNames) return [];
  const exports = resolveExports(entry.resolved);
  if (exports === null) return [];
  return entry.names.filter((n) => !exports.has(n)).map((n) => `${entry.specifier}#${n}`);
}

/** RETIRED-DEAD: a spec whose relative import names a module or export that no longer exists.
 *  A spec with no literal it/test (it only calls a contract helper) is listed under its own path. */
export function findDead(records, imports, resolveExports) {
  const byFile = new Map();
  for (const r of records) byFile.set(r.file, [...(byFile.get(r.file) ?? []), recordId(r)]);
  const out = [];
  for (const [file, entries] of Object.entries(imports)) {
    const missing = entries.flatMap((e) => missingFor(e, resolveExports));
    if (missing.length) {
      const ids = (byFile.get(file) ?? [file]).sort();
      out.push({ bucket: 'RETIRED-DEAD', file, ids, removable: ids.length, detail: `missing ${missing.join(', ')}` });
    }
  }
  return sortCandidates(out);
}

// ---- report ----

export function areaOf(file) {
  const m = /^frontend\/src\/app\/([^/]+)\/.+/.exec(file);
  return m ? m[1] : 'root';
}

function areaTotals(candidates) {
  const totals = new Map();
  for (const c of candidates) totals.set(areaOf(c.file), (totals.get(areaOf(c.file)) ?? 0) + c.removable);
  return [...totals].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
}

function areaSection(area, removable, cands) {
  const lines = [`## ${area} (${removable} removable)`, '', '| # | Bucket | Removable | Tests | Detail |', '|---|---|---|---|---|'];
  cands.forEach((c, i) => lines.push(`| ${i + 1} | ${c.bucket} | ${c.removable} | ${c.ids.length} | ${c.detail.replaceAll('|', '\\|')} |`));
  cands.forEach((c, i) => lines.push('', `**#${i + 1}** \`${c.file}\``, ...c.ids.map((id) => `- \`${id}\``)));
  return [...lines, ''];
}

export function renderReport(analysis) {
  const head = ['# v268 frontend test audit', '',
    `${analysis.specFiles} spec files, ${analysis.tests} tests. Buckets: PARAM, CONTRACT, RETIRED-DEAD`
    + ' (DUP/SUBSUMED are backend-only). Protected and [keep] ids in tests/.audit-keep.toml are excluded.', ''];
  if (!analysis.candidates.length) return [...head, 'No candidates.', ''].join('\n');
  const body = areaTotals(analysis.candidates).flatMap(([area, removable]) =>
    areaSection(area, removable, analysis.candidates.filter((c) => areaOf(c.file) === area)));
  return [...head, ...body].join('\n');
}
