import {
  file, fileExtensions, fileNames, folder, folderExpanded, folderNames, iconDefinitions,
} from "material-icon-theme/dist/material-icons.json";

export type WorkspaceTreeIcon = {
  iconName: string;
  url: string;
};

const icons: Record<string, { iconPath: string } | undefined> = iconDefinitions;
// These dependency SVGs have byte-identical contents. If all copies are emitted,
// Rolldown can choose either original file name for the shared output asset,
// which cascades into unstable chunk hashes.
const duplicateIconFileAliases = new Map([
  ["angular-resolver.clone.svg", "angular-guard.clone.svg"],
  ["dtx.clone.svg", "doctex.clone.svg"],
  ["sty.clone.svg", "latex-package.clone.svg"],
]);
const iconModules = import.meta.glob<string>(
  [
    "../../../node_modules/material-icon-theme/icons/*.svg",
    "!../../../node_modules/material-icon-theme/icons/angular-resolver.clone.svg",
    "!../../../node_modules/material-icon-theme/icons/dtx.clone.svg",
    "!../../../node_modules/material-icon-theme/icons/sty.clone.svg",
  ],
  {
    eager: true,
    import: "default",
    query: "?url&no-inline",
  },
);
const iconUrlsByFileName = new Map(
  Object.entries(iconModules).map(([path, url]) => [path.split("/").at(-1) ?? path, url]),
);
for (const [aliasFileName, canonicalFileName] of duplicateIconFileAliases) {
  const canonicalUrl = iconUrlsByFileName.get(canonicalFileName);
  if (canonicalUrl) iconUrlsByFileName.set(aliasFileName, canonicalUrl);
}

export function getWorkspaceFileIcon(
  path: string,
  fallbackIconName = file || "file",
): WorkspaceTreeIcon {
  const normalizedPath = normalizePath(path);
  const fileName = getBaseName(normalizedPath);
  const iconName =
    findAssociation(fileNames, [
      ...pathSuffixCandidates(normalizedPath),
      fileName,
      fileName.toLowerCase(),
    ])
    ?? findAssociation(fileExtensions, extensionCandidates(fileName));
  return resolveIcon(iconName, fallbackIconName);
}

export function getWorkspaceFolderIcon(
  path: string,
  expanded: boolean,
): WorkspaceTreeIcon {
  const normalizedPath = normalizePath(path);
  const folderName = getBaseName(normalizedPath);
  const defaultIcon = expanded
    ? folderExpanded || "folder-open"
    : folder || "folder";
  const iconName = findAssociation(folderNames, [
    ...pathSuffixCandidates(normalizedPath),
    folderName,
    folderName.toLowerCase(),
  ]);
  // The theme uses the same folder associations with an -open suffix.
  return resolveIcon(expanded && iconName ? `${iconName}-open` : iconName, defaultIcon);
}

function resolveIcon(
  iconName: string | undefined,
  fallbackIconName: string,
): WorkspaceTreeIcon {
  const fallbackName = fallbackIconName || "file";
  const resolvedName = iconName && materialIconUrl(iconName) ? iconName : fallbackName;
  return {
    iconName: resolvedName,
    url: materialIconUrl(resolvedName) ?? materialIconUrl("file") ?? "",
  };
}

function materialIconUrl(iconName: string): string | null {
  const iconPath = icons[iconName]?.iconPath;
  if (!iconPath) return null;
  const fileName = iconPath.split("/").at(-1);
  if (!fileName) return null;
  return iconUrlsByFileName.get(fileName) ?? null;
}

function findAssociation(
  associations: Record<string, string | undefined>,
  candidates: string[],
): string | undefined {
  const seen = new Set<string>();
  for (const candidate of candidates) {
    if (!candidate || seen.has(candidate)) continue;
    seen.add(candidate);
    const iconName = associations[candidate] ?? associations[candidate.toLowerCase()];
    if (iconName) return iconName;
  }
  return undefined;
}

function pathSuffixCandidates(path: string): string[] {
  const parts = path.split("/").filter(Boolean);
  return parts.flatMap((_part, index) => {
    const suffix = parts.slice(index).join("/");
    return [suffix, suffix.toLowerCase()];
  });
}

function extensionCandidates(fileName: string): string[] {
  const lowerFileName = fileName.toLowerCase();
  const parts = lowerFileName.split(".");
  if (parts.length < 2) return [];
  return parts
    .slice(1)
    .map((_part, index) => parts.slice(index + 1).join("."))
    .filter(Boolean);
}

function normalizePath(path: string): string {
  return path.replaceAll("\\", "/");
}

function getBaseName(path: string): string {
  return path.split("/").filter(Boolean).at(-1) ?? path;
}