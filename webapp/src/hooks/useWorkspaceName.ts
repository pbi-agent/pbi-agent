import { msg } from "@/i18n";
import { useQuery } from "@tanstack/react-query";
import { fetchBootstrap } from "../api";

/** What to call the workspace that is open: the end of its path, with as many folders as there is room for. */
export function useWorkspaceName(folders: number): { name: string; path: string } | null {
  const { data } = useQuery({ queryKey: ["bootstrap"], queryFn: fetchBootstrap, staleTime: 30_000 });
  const path = data?.workspace_display_path;
  // The root of a drive has no folders to name.
  const end = path?.split(/[/\\]/).filter(Boolean).slice(-folders).join("/") || path;
  if (!path || !end) return null;
  return { name: data.is_sandbox ? msg("common.sandbox", { value0: end }) : end, path };
}
