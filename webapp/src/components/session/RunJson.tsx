import { memo } from "react";
import styles from "./RunJson.module.css";

// JSON.stringify with two-space indentation puts at most one key and one
// value on each line. Keep punctuation and whitespace intact for selection.
function renderLine(line: string, last: boolean) {
  const indent = line.length - line.trimStart().length;
  const body = line.slice(indent);
  const key = /^"(?:[^"\\]|\\.)*"(?=: )/.exec(body)?.[0];
  const start = key ? key.length + 2 : 0;
  const end = body.endsWith(",") ? body.length - 1 : body.length;
  const value = body.slice(start, end);
  const kind = value.startsWith('"') ? "string" : /^[0-9tfn-]/.test(value) ? "literal" : undefined;
  return (
    <>
      <span className={styles.indent}>{line.slice(0, indent)}</span>
      <span>
        {key && <><span data-token="key">{key}</span>{": "}</>}
        <span data-token={kind}>{value}</span>{body.slice(end)}{last ? null : "\n"}
      </span>
    </>
  );
}

export const RunJson = memo(function RunJson({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <pre data-language="json" className={`${styles.json} m-0 max-h-80 overflow-auto p-3 font-mono text-sm leading-6`}>
      {lines.map((line, index) => (
        <span className={styles.line} key={index}>
          {renderLine(line, index === lines.length - 1)}
        </span>
      ))}
    </pre>
  );
});
