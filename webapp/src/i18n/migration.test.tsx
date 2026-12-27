import { MarkdownContent } from "../components/shared/MarkdownContent";
import { GitStatus } from "../components/workspace/FileParts";
import { CodeView } from "../components/workspace/CodeView";
import { parseFileDiff } from "../components/workspace/diffModel";
import { stageLabel } from "../components/board/stageConfig";
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describeCron, frequencies } from "../components/schedules/scheduleTimes";
import { SessionActionsContext } from "../components/session/sessionActions";
import { SessionWelcome } from "../components/session/SessionWelcome";
import { ToolConfirmation } from "../components/session/ToolConfirmation";
import { formatPasteSnippetSize } from "../lib/pasteSnippets";
import { timeAgo } from "../lib/timeAgo";
import { countLabel, decimal, usd } from "./format";
import { i18n } from "./index";

async function switchTo(language: string) {
  await act(async () => { await i18n.changeLanguage(language); });
}

afterEach(async () => {
  cleanup();
  await switchTo("en");
});

it("updates the draft label in place, keeping the original agent prompt", async () => {
  const suggest = vi.fn();
  render(
    <SessionActionsContext value={{ suggest, reply: vi.fn() }}>
      <SessionWelcome />
    </SessionActionsContext>,
  );
  const button = screen.getByRole("button", { name: /Run tests/ });
  await switchTo("fr");
  expect(screen.getByRole("button", { name: /Exécuter les tests/ })).toBe(button);
  await userEvent.setup().click(button);
  expect(suggest).toHaveBeenCalledWith("Run the relevant tests and summarize any failures.");
});

it.each([["Refuser", "Block"], ["Approuver", "Allow"]])("keeps the protocol value for %s", async (name, access) => {
  const onRespond = vi.fn();
  await switchTo("fr");
  render(<ToolConfirmation isSubmitting={false} onRespond={onRespond} form={{
    title: "Project access",
    fields: [{ id: "access", kind: "single", label: "Control signed-in pages?", options: ["Block", "Allow"] }],
  }} />);
  expect(screen.getByText("Control signed-in pages?")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name }));
  expect(onRespond).toHaveBeenCalledWith({ status: "submitted", values: { access } });
});

it("recomputes locale-aware numbers, dates and counts when switching", async () => {
  expect(countLabel(0, "file")).toBe("0 files");
  expect(frequencies()[0].label).toBe("Every hour");
  await switchTo("fr");
  expect(frequencies()[0].label).toBe("Toutes les heures");
  expect(describeCron("15 17 * * 1-5")).toBe("Du lundi au vendredi à 17:15");
  expect(timeAgo("2026-01-02T12:00:00Z", Date.parse("2026-01-03T13:00:00Z"))).toBe("il y a 1 jour");
  expect(decimal(1234.5, 1)).toBe("1\u202f234,5");
  expect(usd(1.2, 2)).toBe("1,20\u00a0$US");
  expect(countLabel(0, "file")).toBe("0 fichier");
  expect(countLabel(2, "changedFile")).toBe("2 fichiers modifiés");
  expect(formatPasteSnippetSize({ characters: 15, lines: 1 })).toBe("15 caractères, 1 ligne");
  await switchTo("en");
  expect(usd(1.2, 2)).toBe("$1.20");
  expect(countLabel(2, "changedFile")).toBe("2 changed files");
});

it("updates a folded diff and Git status without replacing the underlying rows", async () => {
  const lines = Array.from({ length: 20 }, (_, i) => ` step ${i}`).join("\n");
  const diff = parseFileDiff(`@@ -1,21 +1,21 @@\n${lines}\n-before\n+after\n`);
  render(<><GitStatus status="M" /><CodeView path="demo.txt" diff={diff} lens="diff" /></>);
  const fold = screen.getByRole("button", { name: /Show 17 unchanged lines/ });
  const status = screen.getByRole("img", { name: "Modified" });
  await switchTo("fr");
  expect(fold).toHaveAccessibleName("Afficher 17 lignes inchangées");
  expect(status).toHaveAccessibleName("Modifié");
  expect(status).toHaveAttribute("title", "Modifié");
  expect(status).toHaveTextContent("M");
});

it("updates the actions on an existing Markdown table without translating its cells", async () => {
  render(<MarkdownContent copyable content={"| Name |\n| --- |\n| English content |"} />);
  const download = await screen.findByRole("button", { name: "Download table as CSV" });
  await switchTo("fr");
  expect(download).toHaveAccessibleName("Télécharger le tableau au format CSV");
  expect(screen.getByRole("button", { name: "Copier l’extrait" })).toBeInTheDocument();
  expect(screen.getByRole("cell")).toHaveTextContent("English content");
});

it("only translates fixed board stages, never custom names or stored values", async () => {
  const stages = [{ id: "backlog", name: "Backlog" }, { id: "custom", name: "Done" }, { id: "done", name: "Done" }];
  await switchTo("fr");
  expect(stages.map(stageLabel)).toEqual(["À faire", "Done", "Terminé"]);
  expect(stages.map(stage => stage.name)).toEqual(["Backlog", "Done", "Done"]);
});
