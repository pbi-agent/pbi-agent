import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ToolImageGallery } from "./ToolImageGallery";

const images = Array.from({ length: 7 }, (_, i) => ({ key: `k${i}`, path: `img/${i}.png` }));

describe("ToolImageGallery", () => {
  it("renders all thumbnails with workspace image urls", () => {
    render(<ToolImageGallery images={images} />);
    const options = screen.getAllByRole("option");
    expect(options).toHaveLength(7);
    expect(options[0].querySelector("img")?.getAttribute("src")).toBe("/api/files/image?path=img%2F0.png");
  });

  it("contains overflow even when fewer than five thumbnails exceed the available width", () => {
    render(<ToolImageGallery images={images.slice(0, 3)} />);
    expect(screen.getByRole("listbox")).toHaveClass("overflow-x-auto");
  });

  it("moves selection with arrow keys", () => {
    render(<ToolImageGallery images={images} />);
    const list = screen.getByRole("listbox");
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(screen.getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(list, { key: "ArrowLeft" });
    fireEvent.keyDown(list, { key: "ArrowLeft" });
    expect(screen.getAllByRole("option")[6]).toHaveAttribute("aria-selected", "true");
  });

  it("keeps shortcuts active when a focused zoom control becomes disabled", () => {
    render(<ToolImageGallery images={images} />);
    fireEvent.click(screen.getAllByRole("option")[0]);
    const zoomIn = screen.getByLabelText("Zoom in");
    zoomIn.focus();
    for (let step = 0; step < 6; step++) fireEvent.click(zoomIn);
    expect(zoomIn).toBeDisabled();
    expect(screen.getByLabelText("Fit image")).toHaveFocus();
    fireEvent.keyDown(document.activeElement!, { key: "-" });
    expect(screen.getByLabelText("Reset zoom")).toHaveTextContent("350%");

    const zoomOut = screen.getByLabelText("Zoom out");
    zoomOut.focus();
    for (let step = 0; step < 5; step++) fireEvent.click(zoomOut);
    expect(zoomOut).toBeDisabled();
    expect(screen.getByLabelText("Enlarge image")).toHaveFocus();
    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    expect(screen.getByRole("dialog")).toHaveTextContent("img/1.png");
  });

  it("leaves arrow keys available for native panning of a single image", () => {
    render(<ToolImageGallery images={images.slice(0, 1)} />);
    fireEvent.click(screen.getByRole("option"));
    const image = screen.getByLabelText("Enlarge image");
    image.focus();
    fireEvent.keyDown(image, { key: "+" });
    expect(image).toHaveAccessibleName("Fit image");
    expect(fireEvent.keyDown(image, { key: "ArrowLeft" })).toBe(true);
    expect(fireEvent.keyDown(image, { key: "ArrowRight" })).toBe(true);
  });

  it("opens fullscreen and navigates with arrows", () => {
    render(<ToolImageGallery images={images} />);
    fireEvent.click(screen.getAllByRole("option")[2]);
    expect(screen.getByRole("dialog")).toHaveTextContent("img/2.png");
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowRight" });
    expect(screen.getByRole("dialog")).toHaveTextContent("img/3.png");
    fireEvent.click(screen.getByLabelText("Previous image"));
    expect(screen.getByRole("dialog")).toHaveTextContent("img/2.png");
  });
});
