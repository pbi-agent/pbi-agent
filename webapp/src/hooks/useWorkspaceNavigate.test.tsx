import { act, screen } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { renderWithProviders } from "../test/render";
import { useWorkspaceNavigate } from "./useWorkspaceNavigate";
import { WorkspaceHidden } from "./workspaceHidden";

it("defers session creation redirects captured before Settings opened", () => {
  let finishRequest: () => void;
  function Session() {
    const navigate = useWorkspaceNavigate();
    return <button onClick={() => {
      finishRequest = () => void navigate("/sessions/new-id", { replace: true });
    }}>{useLocation().pathname}</button>;
  }
  const view = (hidden: boolean) => <WorkspaceHidden value={hidden}><Session /></WorkspaceHidden>;
  const { rerender } = renderWithProviders(view(false), { route: "/sessions" });
  screen.getByRole("button").click();
  rerender(view(true));
  act(() => finishRequest());
  expect(screen.getByRole("button")).toHaveTextContent(/^\/sessions$/);
  rerender(view(false));
  expect(screen.getByRole("button")).toHaveTextContent("/sessions/new-id");
});
