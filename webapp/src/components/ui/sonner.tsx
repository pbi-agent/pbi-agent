import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon,
} from "lucide-react"
import { Toaster as Sonner, type ToasterProps } from "sonner"

import { useTheme } from "@/components/ThemeProvider"

// Local changes: the theme comes from the app instead of `next-themes`, and
// toasts stay usable while a Radix dialog is open. Such a dialog turns off
// pointer events on the body and closes on any press outside of it.
const Toaster = ({ ...props }: ToasterProps) => {
  const { theme } = useTheme()

  return (
    <div onPointerDown={(event) => event.stopPropagation()}>
      <Sonner
        theme={theme === "prism" ? "dark" : theme}
        className="toaster group"
        icons={{
          success: <CircleCheckIcon className="size-4" />,
          info: <InfoIcon className="size-4" />,
          warning: <TriangleAlertIcon className="size-4" />,
          error: <OctagonXIcon className="size-4" />,
          loading: <Loader2Icon className="size-4 animate-spin" />,
        }}
        style={
          {
            "--normal-bg": "var(--popover)",
            "--normal-text": "var(--popover-foreground)",
            "--normal-border": "var(--border)",
            "--border-radius": "var(--radius)",
          } as React.CSSProperties
        }
        toastOptions={{ style: { pointerEvents: "auto" } }}
        {...props}
      />
    </div>
  )
}

export { Toaster }
