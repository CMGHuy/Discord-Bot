/**
 * v268 frontend test audit, the pure half: spec records, shape hash, PARAM and CONTRACT
 * (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md §1 "Frontend mirror").
 * Mirrors scripts/dev/testaudit/{shapes,buckets}.py over the TypeScript AST. No I/O here:
 * test-audit.mjs reads the files. DUP and SUBSUMED are out of scope for the frontend
 * (Vitest coverage is per run, not per test).
 */
import { createHash } from 'node:crypto';
import { posix } from 'node:path';
import ts from 'typescript';

export const MERGE_BUCKETS = Object.freeze(['PARAM', 'CONTRACT']);
export const CONTRACT_MIN_OWNERS = 3;
const TEST_ROOTS = new Set(['it', 'test', 'fit', 'xit']);
const SUITE_ROOTS = new Set(['describe', 'fdescribe', 'xdescribe']);
const KEEP_TABLES = ['protected', 'keep', 'renamed'];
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
