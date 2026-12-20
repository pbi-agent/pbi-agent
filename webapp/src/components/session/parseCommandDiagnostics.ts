export type DiagnosticFrame = { path: string; line: number; label: string };
export type TestReport = { runner: string; counts: Map<string, number>; failures: string[]; suites: string[] };

// Only recognize runner summaries, not arbitrary numbers in shell output.
function testReport(lines: string[]): TestReport | null {
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i].trim();
    if (line.length > 2000) continue;
    const vitest = /^Tests\s+\d+ (?:passed|failed|skipped|todo)\b.*\(\d+\)$/.test(line);
    const pytest = /^=*\s*\d+ (?:passed|failed|skipped|errors?|xfailed|xpassed|deselected)\b.* in [\d.]+s\b/.test(line);
    if (!vitest && !pytest) continue;
    const counts = new Map<string, number>();
    for (const [, n, key] of line.matchAll(/(\d+) (passed|failed|skipped|todo|errors?|xfailed|xpassed|deselected)\b/g)) {
      counts.set(key, Number(n));
    }
    const failures = new Set<string>();
    const suites = new Set<string>();
    for (const row of lines) {
      if (row.length > 2000) continue;
      if (vitest && /^\s*[✓❯✗×]\s+.+\(\d+ tests?\b/.test(row) && suites.size < 100) {
        suites.add(row.trim());
      }
      const failure = /^\s*(?:FAILED|FAIL|ERROR)\s+(.+)/.exec(row);
      if (failure && failures.size < 20) failures.add(failure[1].trim());
    }
    return { runner: vitest ? "Vitest" : "pytest", counts, failures: [...failures], suites: [...suites] };
  }
  return null;
}

export function commandDiagnostics(output: string, cwd: string, failed: boolean, workspaceRoot?: string | null) {
  const ansiColor = new RegExp(`${String.fromCharCode(27)}\\[[\\d;]*m`, "g");
  const lines = output.slice(-200_000).replace(ansiColor, "").split(/\r?\n/);
  const tests = testReport(lines);
  const frames = new Map<string, DiagnosticFrame>();
  if (failed || tests?.failures.length) {
    let lintPath = "";
    for (const raw of lines) {
      const row = raw.trim();
      if (row.length > 2000) continue;
      if (/^(?:\/|[A-Za-z]:[\\/]).+\.[cm]?[jt]sx?$/.test(row)) {
        lintPath = row;
        continue;
      }
      const lint = lintPath && /^(\d+):\d+\s+(?:error|warning)\b/.exec(row);
      const match = /^File "([^"]+)", line (\d+)/.exec(row)
        ?? /^(?:at (?:[^()]*\()?|❯ |→ |--> ?|\w+: )?([^\s()]+?\.[\w]+)(?::(\d+)(?::\d+)?|\((\d+),\d+\))(?=[\s:)]|$)/.exec(row);
      if (!match && !lint) continue;
      const line = Number(match ? match[2] ?? match[3] : lint && lint[1]);
      if (!Number.isSafeInteger(line) || line < 1) continue;
      let path = (match ? match[1] : lintPath).replaceAll("\\", "/");
      if (!path.startsWith("/") && !/^[a-z]:/i.test(path) && cwd !== ".") path = `${cwd}/${path}`;
      const root = workspaceRoot?.replaceAll("\\", "/").replace(/\/$/, "");
      if (root && path.startsWith(`${root}/`)) path = path.slice(root.length + 1);
      if (/^(?:\/|<)|[:?#]|(?:^|\/)\.\.(?:\/|$)/.test(path)) continue;
      path = path.replace(/^(?:\.\/)+/, "");
      const label = `${path}:${line}`;
      frames.set(label, { path, line, label });
      if (frames.size >= 20) break;
    }
  }
  return { tests, frames: [...frames.values()] };
}
