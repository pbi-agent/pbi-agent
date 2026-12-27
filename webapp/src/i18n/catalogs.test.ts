import { i18n } from "./index";

// Compare raw resources: calling t() would hide missing French keys behind English fallback.
function catalogShape(resource: unknown, path = ""): Record<string, string[]> {
  if (typeof resource === "string") {
    if (!resource.trim()) throw new Error(`Empty translation: ${path}`);
    const variables = [...resource.matchAll(/{{\s*([^{}]+?)\s*}}/g)].map(match => match[1]);
    if (/[{}]/.test(resource.replace(/{{[^{}]+}}/g, ""))) throw new Error(`Malformed interpolation: ${path}`);
    return { [path]: variables.sort() };
  }
  if (!resource || typeof resource !== "object" || Array.isArray(resource)) {
    throw new Error(`Invalid translation at ${path}`);
  }
  return Object.fromEntries(Object.entries(resource).flatMap(([key, value]) =>
    Object.entries(catalogShape(value, path ? `${path}.${key}` : key))));
}

it("ships identical English and French keys, plural forms and interpolation variables", () => {
  const english = catalogShape(i18n.getDataByLanguage("en"));
  expect(Object.keys(english).length).toBeGreaterThan(0);
  expect(catalogShape(i18n.getDataByLanguage("fr"))).toEqual(english);
});

it("keeps French punctuation on the same line as the word before it", () => {
  const breakable = JSON.stringify(i18n.getDataByLanguage("fr")).match(/[^"]* (?:[:;?!»%](?=[\s.,)"]))[^"]*|[^"]*« [^"]*/g);
  expect(breakable).toBeNull();
});

it("falls back to English for missing French labels in every namespace", async () => {
  const isolated = i18n.cloneInstance({ forkResourceStore: true });
  await isolated.changeLanguage("fr");
  expect(isolated.t("settings")).toBe("Paramètres");
  for (const ns of ["navigation", "settings", "ui"] as const) {
    isolated.removeResourceBundle("fr", ns);
  }
  expect(isolated.t("settings")).toBe("Settings");
  expect(isolated.t("settings:language")).toBe("Language");
  expect(isolated.t("ui:board.editStages")).toBe("Edit Stages");
  expect(isolated.t("ui:session.runTests")).toBe("Run tests");
  expect(isolated.t("ui:workspace.files")).toBe("Files");
  expect(isolated.t("ui:dashboard.dashboard")).toBe("Observability");
  expect(isolated.t("ui:schedules.runNow")).toBe("Run now");
  expect(isolated.t("ui:counts.file", { count: 2, amount: 2 })).toBe("2 files");
});
