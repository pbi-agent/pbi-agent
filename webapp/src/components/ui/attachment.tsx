import type { ComponentProps } from "react";
import { XIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

export function Attachment({
  layout = "row",
  className,
  ...props
}: ComponentProps<"div"> & { layout?: "row" | "stack" }) {
  return (
    <div
      data-slot="attachment"
      className={cn(
        "flex min-w-0 rounded-md border bg-card text-left font-normal text-card-foreground",
        layout === "stack" ? "flex-col gap-1 p-2" : "items-center gap-2 p-1",
        className,
      )}
      {...props}
    />
  );
}

export function AttachmentRemove({
  label, onRemove, disabled, className,
}: {
  label: string;
  onRemove: () => void;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-xs"
      className={className}
      aria-label={label}
      onClick={onRemove}
      disabled={disabled}
    >
      <XIcon aria-hidden="true" />
    </Button>
  );
}
