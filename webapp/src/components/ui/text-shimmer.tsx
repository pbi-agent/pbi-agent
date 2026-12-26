import * as React from "react"

/** Text with a light that sweeps across it while `active`. Styled in primitives.css. */
function TextShimmer({
  text,
  active = true,
  ...props
}: Omit<React.ComponentProps<"span">, "children"> & {
  text: string
  active?: boolean
}) {
  return (
    <span
      data-component="text-shimmer"
      data-active={active ? "true" : "false"}
      aria-label={text}
      {...props}
    >
      <span data-slot="text-shimmer-char">
        <span data-slot="text-shimmer-char-base" aria-hidden="true">
          {text}
        </span>
        <span
          data-slot="text-shimmer-char-shimmer"
          data-run={active ? "true" : "false"}
          data-text={text}
          aria-hidden="true"
        />
      </span>
    </span>
  )
}

export { TextShimmer }
