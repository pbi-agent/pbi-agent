import type { LucideIcon } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { DropdownMenuRadioItem } from "../ui/dropdown-menu";

/** One of several places to choose from, with a line about it. */
export function MenuChoice({ icon: Icon, title, detail, children, ...props }: Omit<ComponentProps<typeof DropdownMenuRadioItem>, "title"> & {
  icon: LucideIcon;
  title: string;
  detail: string;
  children?: ReactNode;
}) {
  return (
    <DropdownMenuRadioItem {...props}>
      <Icon aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{title}</span>
        <span className="block text-xs text-muted-foreground">{detail}</span>
      </span>
      {children}
    </DropdownMenuRadioItem>
  );
}
