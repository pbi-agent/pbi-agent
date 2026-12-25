export function downloadBlob(filename: string, content: string | Blob, type: string): void {
  const url = URL.createObjectURL(typeof content === "string" ? new Blob([content], { type: `${type};charset=utf-8` }) : content);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  // Safari still reads the URL after the click returns.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const SIGNED_NUMBER = /^[+-](?:(?:\d+(?:[.,]\d+)*|\.\d+)(?:e[+-]?\d+)?%?)?$/i;

function csvCell(value: string): string {
  // Spreadsheets run cells such as `=HYPERLINK(...)` or `+1+2`, also with
  // full-width signs. Only a lone sign or a complete signed number is safe.
  const formula = /^[=@+\-＝＠＋－]/.test(value) && !SIGNED_NUMBER.test(value);
  const safe = formula ? `'${value}` : value;
  return /[",\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
}

/** CSV with a byte order mark, which Excel needs to read UTF-8. */
export function toCsv(rows: string[][]): string {
  return `\uFEFF${rows.map(row => row.map(csvCell).join(",")).join("\r\n")}\r\n`;
}
