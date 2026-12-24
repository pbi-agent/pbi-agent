import * as React from "react"

import { cn } from "@/lib/utils"

const COLUMNS = 24
const LINES = 5
const MARGIN = { x: 10, y: 3 }
const PITCH = 10
const CELL = 8
const WIDTH = (COLUMNS + MARGIN.x * 2) * PITCH
const HEIGHT = (LINES * 2 + MARGIN.y * 2) * PITCH

const CELLS = Array.from({ length: COLUMNS * LINES * 2 }, (_, index) => ({
  column: index % COLUMNS,
  row: Math.floor(index / COLUMNS),
}))

// Round zero-length dashes draw one dot per cell with a single path.
const DOTS = Array.from(
  { length: HEIGHT / PITCH },
  (_, row) => `M${PITCH / 2} ${(row + 0.5) * PITCH}H${WIDTH}`
).join("")

function isLit(art: readonly string[], column: number, row: number) {
  const offset = Math.floor((COLUMNS - art[0].length) / 2)
  const block = art[row >> 1][column - offset]
  return block === "█" || block === (row % 2 ? "▄" : "▀")
}

/**
 * Decorative pixel display on a grid of dots. `art` is five lines of up to 24
 * half blocks (`█`, `▀`, `▄`), so each line draws two rows. Changing it morphs
 * the picture. Lit cells take the text color.
 */
function DotMatrix({
  art,
  className,
  ...props
}: Omit<React.ComponentProps<"svg">, "children"> & { art: readonly string[] }) {
  const fade = React.useId()
  return (
    <svg
      data-slot="dot-matrix"
      aria-hidden="true"
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      className={cn("w-full max-w-110", className)}
      {...props}
    >
      <radialGradient id={fade}>
        <stop offset="0.4" stopColor="var(--border)" />
        <stop offset="1" stopColor="var(--border)" stopOpacity="0" />
      </radialGradient>
      <path
        d={DOTS}
        stroke={`url(#${fade})`}
        strokeWidth="3"
        strokeLinecap="round"
        strokeDasharray={`0 ${PITCH}`}
      />
      {CELLS.map(({ column, row }) => (
        <rect
          key={`${column}-${row}`}
          data-lit={isLit(art, column, row) ? "" : undefined}
          x={(MARGIN.x + column) * PITCH + 1}
          y={(MARGIN.y + row) * PITCH + 1}
          width={CELL}
          height={CELL}
          rx="1.5"
          style={{ "--column": column } as React.CSSProperties}
        />
      ))}
    </svg>
  )
}

export { DotMatrix }
