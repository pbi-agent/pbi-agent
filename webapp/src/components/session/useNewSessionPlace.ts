import { useCallback, useState } from "react";
import type { SessionPlaceRequest } from "../../api-types.generated";
import { useGitWork } from "../workspace/useGitWork";
import type { useSessionWorkspace } from "./useSessionWorkspace";

/** A new worktree starts from a branch, or from where the project folder is. */
export type PlaceChoice =
  | { kind: "project" }
  | { kind: "new"; base: string | null }
  | { kind: "existing"; path: string; name: string };

/** What the user picked for the next session. Every session starts with the default again. */
export function usePlaceChoice(isNew: boolean, workspaceKey: string | undefined) {
  const [choice, choose] = useState<PlaceChoice | null>(null);
  const [chosenIn, setChosenIn] = useState(workspaceKey);
  // Worktrees and branches belong to one workspace.
  if (chosenIn !== workspaceKey) {
    setChosenIn(workspaceKey);
    choose(null);
  }
  if (!isNew && choice !== null) choose(null);
  return {
    choice: isNew ? choice : null,
    choose,
    /** The folder of the session, as long as that is known before it starts. */
    folder: isNew && choice?.kind === "existing" ? choice.path : null,
  };
}

/** Where the next session works: in the project folder, in a new worktree, or in one that exists. */
export function useNewSessionPlace(
  { choice, choose }: ReturnType<typeof usePlaceChoice>,
  workspace: ReturnType<typeof useSessionWorkspace>,
  { isNew, worktreeByDefault, creating }: { isNew: boolean; worktreeByDefault: boolean; creating: boolean },
) {
  const { history } = useGitWork(workspace, false);
  const available = isNew && (choice?.kind === "existing" || history?.worktrees === true);
  const place: PlaceChoice = (available ? choice : null) ?? (available && worktreeByDefault ? { kind: "new", base: null } : { kind: "project" });
  const inProject = place.kind === "project";
  return {
    available,
    place,
    choose,
    toggle: useCallback(() => choose(inProject ? { kind: "new", base: null } : { kind: "project" }), [choose, inProject]),
    /** A large project takes a moment to copy. */
    creating: creating && place.kind === "new",
    /** What the server needs to know. */
    request: (): SessionPlaceRequest | undefined => {
      if (place.kind === "project") return undefined;
      return place.kind === "existing" ? { path: place.path } : { base: place.base ?? "" };
    },
  };
}

export type NewSessionPlace = ReturnType<typeof useNewSessionPlace>;
