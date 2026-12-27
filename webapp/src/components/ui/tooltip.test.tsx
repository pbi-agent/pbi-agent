import { act, fireEvent, render, screen } from "@testing-library/react";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "./tooltip";

it("delays the first tooltip but opens nearby shortcuts immediately", () => {
  vi.useFakeTimers();
  try {
    render(
      <TooltipProvider>
        {["Copy", "Download"].map((name) => (
          <TooltipProvider key={name}>
            <Tooltip>
              <TooltipTrigger>{name}</TooltipTrigger>
              <TooltipContent>{name}</TooltipContent>
            </Tooltip>
          </TooltipProvider>
        ))}
      </TooltipProvider>,
    );
    const [copy, download] = screen.getAllByRole("button");
    fireEvent.pointerMove(copy);
    act(() => { vi.advanceTimersByTime(200); });
    expect(screen.queryByRole("tooltip")).toBeNull();
    act(() => { vi.advanceTimersByTime(150); });
    expect(screen.getByRole("tooltip")).toHaveTextContent("Copy");
    fireEvent.pointerDown(copy);
    fireEvent.pointerMove(download);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Download");
  } finally {
    vi.useRealTimers();
  }
});
