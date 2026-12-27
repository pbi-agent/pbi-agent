import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils"
import { Loader2Icon } from "lucide-react"

function Spinner({ className, ...props }: React.ComponentProps<"svg">) {
  const { t: msg } = useTranslation("ui");
  return (
    <Loader2Icon data-slot="spinner" role="status" aria-label={msg("other.loading")} className={cn("size-4 animate-spin", className)} {...props} />
  )
}

export { Spinner }
