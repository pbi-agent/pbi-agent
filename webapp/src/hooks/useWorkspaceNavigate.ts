import { useCallback, useContext, useLayoutEffect, useRef } from "react";
import { useNavigate, type NavigateOptions } from "react-router-dom";
import { WorkspaceHidden } from "./workspaceHidden";

/** A session request can finish after the user has started editing Settings. */
export function useWorkspaceNavigate() {
  const navigate = useNavigate();
  const hidden = useContext(WorkspaceHidden);
  const suspended = useRef(hidden);
  const pending = useRef<{ path: string; options?: NavigateOptions } | null>(null);

  useLayoutEffect(() => {
    suspended.current = hidden;
    if (!hidden && pending.current) {
      const { path, options } = pending.current;
      pending.current = null;
      void navigate(path, options);
    }
  }, [hidden, navigate]);

  return useCallback((path: string, options?: NavigateOptions) => {
    if (suspended.current) {
      pending.current = { path, options };
      return;
    }
    return navigate(path, options);
  }, [navigate]);
}
