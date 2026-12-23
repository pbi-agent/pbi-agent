// Use ESLint's own function locations and the same parsed tree for names and spans.
import { Linter } from "eslint";
import tseslint from "typescript-eslint";

const scopes = new Set([
  "FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression",
  "ClassDeclaration", "ClassExpression",
]);

function nameOf(node) {
  const parent = node.parent;
  if (node.id?.name) return node.id.name;
  if (parent.type === "VariableDeclarator") return parent.id.name;
  if (parent.key) return parent.key.name ?? parent.key.value;
  if (parent.type === "CallExpression") {
    const label = parent.arguments[0]?.value;
    if (typeof label === "string") return label;
    if (parent.parent.type === "VariableDeclarator") return parent.parent.id.name;
  }
  return "<anonymous>";
}

function functionAt(tree, msg) {
  const index = tree.getIndexFromLoc({line: msg.line, column: msg.column - 1});
  let node = tree.getNodeByRangeIndex(index);
  while (node) {
    if (node.type === msg.nodeType) return node;
    // Method diagnostics start on the key, outside the FunctionExpression.
    if (node.value?.type === msg.nodeType) return node.value;
    node = node.parent;
  }
  throw new Error(`Unknown function at ${msg.line}:${msg.column}`);
}

function classify(path, name) {
  if (/^use[A-Z]/.test(name)) return "hook";
  if (path.endsWith(".tsx") && /^[A-Z]/.test(name)) return "component";
  return "function";
}

function analyze(path, text) {
  const linter = new Linter();
  const messages = linter.verify(text, {
    files: ["**/*.{tsx,ts}"],
    languageOptions: { parser: tseslint.parser },
    rules: { complexity: ["warn", 0] },
  }, { filename: path, allowInlineConfig: false });
  const tree = linter.getSourceCode();
  const rows = [];
  for (const msg of messages) {
    if (msg.fatal) throw new Error(`${path}:${msg.line}: ${msg.message}`);
    if (!scopes.has(msg.nodeType)) continue;
    const fn = functionAt(tree, msg);
    // Suite containers are scopes, not individual tests.
    const callee = fn.parent.callee;
    if (["describe", "suite"].includes(callee?.name ?? callee?.object?.name)) continue;
    const names = [];
    for (let node = fn; node; node = node.parent) {
      if (scopes.has(node.type)) names.unshift(nameOf(node) || "<anonymous>");
    }
    const kind = classify(path, names.at(-1));
    const complexity = Number(msg.message.match(/complexity of (\d+)/)[1]);
    rows.push([names.join("."), fn.loc.start.line, fn.loc.end.line, kind, complexity]);
  }
  return rows;
}

const files = await Bun.stdin.json();
const rows = Object.entries(files).map(([path, text]) => [path, analyze(path, text)]);
console.log(JSON.stringify(Object.fromEntries(rows)));
