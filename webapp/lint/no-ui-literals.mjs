// A guard, not a proof: text from helpers, constants or lookup maps rendered elsewhere is not traced.
// Inspect output positions only. Never translate protocol values, prompts, or user content.
const displayProp = /^(?:aria-label|aria-description|aria-valuetext|aria-roledescription|heading|emptyText|alt|children|title|placeholder|description|hint|label|message|tooltip|caption|accessibleName|\w+(?:Label|Title|Placeholder|Description|Message|Hint))$/;

// Product names, language names, technical notation and examples shared by both locales.
const invariant = new Set([
  "API", "Ada", "Agent", "Agents", "Arguments", "Actions", "CSS", "Commits", "Date", "Diff",
  "English", "Français", "Hooks", "Image", "Kanban", "Maintenance", "Markdown", "Message",
  "Note", "Notes", "Notifications", "Session", "Sessions", "Source", "STT", "Telegram", "Terminal",
  "UTC", "computer", "global", "my-gcp-project", "pbi-agent/kits", "PBI_AGENT_TELEGRAM_BOT_TOKEN",
  "Enter", "Esc", "Tab", "Space", "Trace (", "Total", "agent", "(agent)", "sub_agent",
  "⇧Tab", "Shift+Tab", "Ctrl+", "123:abc", "sk-…", "https://api.example.com/v1",
]);

export default {
  meta: {
    type: "problem",
    schema: [],
    messages: { untranslated: "Translate UI text ‘{{text}}’ using a catalog key." },
  },
  create(context) {
    function check(node, value) {
      const text = value.trim();
      if (!/\p{L}/u.test(text) || invariant.has(text) || /^[A-Z]$/.test(text)) return;
      context.report({ node, messageId: "untranslated", data: { text } });
    }

    function inspect(node) {
      if (!node) return;
      switch (node.type) {
        case "Literal":
          if (typeof node.value === "string") check(node, node.value);
          break;
        case "TemplateLiteral":
          for (const part of node.quasis) check(part, part.value.raw);
          break;
        case "ConditionalExpression":
          inspect(node.consequent);
          inspect(node.alternate);
          break;
        case "LogicalExpression":
          if (node.operator !== "&&") inspect(node.left);
          inspect(node.right);
          break;
        case "BinaryExpression":
          if (node.operator === "+") {
            inspect(node.left);
            inspect(node.right);
          }
          break;
        // Labels resolved on use: { get label() { return … } }, () => …
        case "ArrowFunctionExpression":
        case "FunctionExpression":
          if (node.body.type === "BlockStatement") inspectReturns(node.body);
          else inspect(node.body);
          break;
      }
    }

    function inspectReturns(node) {
      if (!node) return;
      switch (node.type) {
        case "ReturnStatement": inspect(node.argument); break;
        case "BlockStatement": node.body.forEach(inspectReturns); break;
        case "IfStatement": inspectReturns(node.consequent); inspectReturns(node.alternate); break;
        case "SwitchStatement": node.cases.forEach(({ consequent }) => consequent.forEach(inspectReturns)); break;
      }
    }

    return {
      CallExpression(node) {
        const { callee } = node;
        const isToast = callee.type === "MemberExpression" && callee.object.name === "toast";
        if (isToast || /^(?:toast|set\w*Error)$/.test(callee.name ?? "")) inspect(node.arguments[0]);
      },
      JSXText(node) { check(node, node.value); },
      JSXAttribute(node) {
        if (displayProp.test(node.name.name)) inspect(node.value);
      },
      JSXExpressionContainer(node) {
        const parent = node.parent;
        if (parent.type !== "JSXAttribute" || displayProp.test(parent.name.name)) inspect(node.expression);
      },
      Property(node) {
        // Object keys in the API/store layer describe wire payloads, not render props.
        if (!context.filename.replaceAll("\\", "/").includes("/components/")) return;
        if (node.computed || node.kind === "set") return;
        if (displayProp.test(node.key.name ?? node.key.value)) inspect(node.value);
      },
    };
  },
};
