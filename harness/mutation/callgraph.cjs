// Routes, and the functions behind them, by static analysis (S-QA-060). TypeScript only parses and binds the files:
// none of their code runs.
//
//   node callgraph.cjs ROOT FILES.json OUT.json
//
// FILES.json lists the source files, relative to ROOT. OUT.json:
//   routes     {method, path, file, start, end, handler, resolved, calls}. `start` to `end` is the whole registration,
//              which holds an inline handler. `handler` is the function ID of a named one. `path` is null when it
//              isn't a fixed string, and `resolved` is false when the path or the handler can't be found.
//   functions  {name, file, start, end, calls} of each function a route reaches; its index is its ID.
// Positions are [line, column], from 1. `calls` lists the functions a piece of code calls or names. Names are resolved
// through imports by the type checker, so two files' functions of the same name stay apart. Code that arrives as a
// value (an interface's method, a parameter, a lookup table) has no body to point at and is missed.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

const VERBS = new Set(["get", "post", "put", "patch", "delete", "head", "options", "all"]);
const [root, filesPath, outPath] = process.argv.slice(2);
const rel = JSON.parse(fs.readFileSync(filesPath, "utf8"));
const names = new Map(rel.map((f) => [path.resolve(root, f), f]));
const program = ts.createProgram([...names.keys()], {
  allowJs: true, noEmit: true, skipLibCheck: true, types: [], strict: true, jsx: ts.JsxEmit.Preserve,
  target: ts.ScriptTarget.ESNext, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
});
const checker = program.getTypeChecker();
const functions = [];
const ids = new Map();

const unwrap = (n) => {
  while (n && (ts.isParenthesizedExpression(n) || ts.isAsExpression(n) || ts.isSatisfiesExpression(n) || ts.isNonNullExpression(n))) n = n.expression;
  return n;
};
const isInline = (n) => ts.isArrowFunction(n) || ts.isFunctionExpression(n);
const fileOf = (n) => names.get(path.resolve(n.getSourceFile().fileName));

function at(node, pos) {
  const { line, character } = node.getSourceFile().getLineAndCharacterOfPosition(pos);
  return [line + 1, character + 1];
}
const span = (node) => ({ start: at(node, node.getStart()), end: at(node, node.getEnd()) });

/** The function with a body that a declaration stands for, or undefined. */
function functionOf(decl, constructed) {
  if (ts.isClassLike(decl)) return constructed ? decl.members.find((m) => ts.isConstructorDeclaration(m) && m.body) : undefined;
  if (ts.isFunctionLike(decl)) return decl.body ? decl : undefined;
  if (ts.isVariableDeclaration(decl) || ts.isPropertyDeclaration(decl) || ts.isPropertyAssignment(decl)) {
    const init = unwrap(decl.initializer);
    return init && isInline(init) ? decl : undefined;
  }
  return undefined;
}

function symbolOf(node) {
  let symbol = checker.getSymbolAtLocation(node);
  if (node.parent && ts.isShorthandPropertyAssignment(node.parent)) symbol = checker.getShorthandAssignmentValueSymbol(node.parent);
  for (let i = 0; symbol && i < 5; i++) {
    const short = symbol.declarations?.find(ts.isShorthandPropertyAssignment);
    if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    else if (short) symbol = checker.getShorthandAssignmentValueSymbol(short);
    else break;
  }
  return symbol;
}

/** The ID of the function that an identifier names, or undefined. */
function target(node) {
  const constructed = ts.isNewExpression(node.parent) && node.parent.expression === node;
  for (const decl of symbolOf(node)?.declarations ?? []) {
    const fn = functionOf(decl, constructed);
    if (fn && fileOf(fn)) return idOf(fn);
  }
  return undefined;
}

function nameOf(fn) {
  const text = ts.isConstructorDeclaration(fn) ? "constructor" : fn.name ? fn.name.getText() : "default";
  const own = /^#?[A-Za-z_$][\w$]*$/.test(text) ? text : "computed";
  const holder = ts.isClassLike(fn.parent) ? fn.parent.name?.text : undefined;
  return holder ? `${holder}.${own}` : own;
}

function idOf(fn) {
  if (!ids.has(fn)) {
    ids.set(fn, functions.length);
    functions.push({ name: nameOf(fn), file: fileOf(fn), ...span(fn), node: fn });
  }
  return ids.get(fn);
}

/** The functions that the code under `unit` calls or names. One declared inside `unit` is part of it. */
function callsOf(unit) {
  const found = new Set();
  const visit = (node) => {
    if (ts.isTypeNode(node) && !ts.isExpressionWithTypeArguments(node)) return;
    if (ts.isIdentifier(node) || ts.isPrivateIdentifier(node)) {
      const id = target(node);
      if (id === undefined) return;
      const fn = functions[id].node;
      const inside = fn.getSourceFile() === unit.getSourceFile() && fn.getStart() >= unit.getStart() && fn.getEnd() <= unit.getEnd();
      if (!inside) found.add(id);
      return;
    }
    ts.forEachChild(node, visit);
  };
  visit(unit);
  return [...found].sort((a, b) => a - b);
}

/** {handler, resolved} for a route's last argument. A wrapper call counts when an inline function or its own name does. */
function handlerOf(arg) {
  const node = unwrap(arg);
  if (isInline(node) || ts.isMethodDeclaration(node)) return { handler: null, resolved: true };
  if (ts.isIdentifier(node) || ts.isPropertyAccessExpression(node)) {
    const id = target(ts.isIdentifier(node) ? node : node.name);
    return { handler: id ?? null, resolved: id !== undefined };
  }
  if (ts.isCallExpression(node)) {
    if (node.arguments.some((a) => isInline(unwrap(a)))) return { handler: null, resolved: true };
    return handlerOf(node.expression);
  }
  return { handler: null, resolved: false };
}

/** A fixed string's value, also through a constant; undefined for anything else. */
function textOf(node) {
  const type = node && checker.getTypeAtLocation(node);
  return type && type.isStringLiteral() ? type.value : undefined;
}
/** Can the argument be a function? Yes when its type isn't known. */
const callable = (node) => {
  const type = checker.getTypeAtLocation(node);
  return (type.flags & (ts.TypeFlags.Any | ts.TypeFlags.Unknown)) !== 0 || type.getCallSignatures().length > 0;
};

const routes = [];
function addRoute(call, method, route, arg) {
  const fixed = route !== undefined && method !== undefined;
  const { handler, resolved } = arg ? handlerOf(arg) : { handler: null, resolved: false };
  routes.push({ method: method ?? null, path: route ?? null, file: fileOf(call), ...span(call), handler, resolved: fixed && resolved, calls: callsOf(call) });
}

function findRoutes(node) {
  if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
    const verb = node.expression.name.text;
    const args = node.arguments;
    if (VERBS.has(verb) && args.length >= 2) {
      const route = textOf(args[0]);
      const last = args[args.length - 1];
      if ((route === undefined || route.startsWith("/")) && callable(last)) addRoute(node, verb, route, last);
    } else if (verb === "route" && args.length === 1 && ts.isObjectLiteralExpression(args[0])) {
      const prop = (...keys) => args[0].properties.find((p) => p.name && keys.includes(p.name.getText()));
      const value = (p) => p && (ts.isPropertyAssignment(p) ? p.initializer : ts.isShorthandPropertyAssignment(p) ? p.name : undefined);
      const url = prop("url", "path");
      const handler = prop("handler");
      if (url && handler) {
        const method = value(prop("method"));
        const list = method && ts.isArrayLiteralExpression(method) ? [...method.elements] : [method];
        for (const m of list) addRoute(node, textOf(m)?.toLowerCase(), textOf(value(url)), ts.isMethodDeclaration(handler) ? handler : value(handler));
      }
    }
  }
  ts.forEachChild(node, findRoutes);
}

for (const file of names.keys()) {
  const source = program.getSourceFile(file);
  if (source) findRoutes(source);
}
// callsOf() can add functions, so this walks the list while it grows.
for (let i = 0; i < functions.length; i++) functions[i].calls = callsOf(functions[i].node);
fs.writeFileSync(outPath, JSON.stringify({ routes, functions: functions.map(({ node, ...f }) => f) }));
