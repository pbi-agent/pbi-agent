import { SearchIcon } from "lucide-react";
import { useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { InputGroup, InputGroupAddon, InputGroupInput } from "../ui/input-group";

const ROW = "flex w-full min-w-0 cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-left data-picked:bg-hover [&_svg]:size-3.5 [&_svg]:shrink-0";

/** One line of text, with more about it below. */
export function PickText({ title, detail }: { title: string; detail: string }) {
  return (
    <span className="min-w-0 flex-1">
      <span className="block truncate font-medium">{title}</span>
      <span className="block truncate text-xs text-muted-foreground" title={detail}>{detail}</span>
    </span>
  );
}

/** A field that filters a list. The keyboard stays in the field and moves through the list. */
export function PickList<Item extends { key: string }>({ label, listLabel, query, onQuery, items, busy = false, isFaint, onPick, children }: {
  /** Names the field, and stands in it while it is empty. */
  label: string;
  listLabel: string;
  query: string;
  onQuery: (query: string) => void;
  items: Item[];
  busy?: boolean;
  isFaint?: (item: Item) => boolean;
  onPick: (item: Item) => void;
  children: (item: Item) => ReactNode;
}) {
  const id = useId();
  const [picked, setPicked] = useState(0);

  function onKeyDown(event: KeyboardEvent) {
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (step && items.length) setPicked((picked + step + items.length) % items.length);
    else if (event.key === "Enter" && !event.nativeEvent.isComposing) {
      const item = items.at(picked);
      if (item) onPick(item);
    } else return;
    event.preventDefault();
  }

  return (
    <>
      <InputGroup>
        <InputGroupAddon><SearchIcon aria-hidden="true" /></InputGroupAddon>
        <InputGroupInput
          autoFocus
          role="combobox"
          aria-label={label}
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-activedescendant={items.length ? `${id}-${picked}` : undefined}
          placeholder={label}
          autoComplete="off"
          spellCheck={false}
          value={query}
          onChange={(event) => {
            onQuery(event.target.value);
            setPicked(0);
          }}
          onKeyDown={onKeyDown}
        />
      </InputGroup>
      <ul id={`${id}-list`} role="listbox" aria-label={listLabel} aria-busy={busy} className={cn("-mx-1 max-h-80 overflow-y-auto", busy && "opacity-60")}>
        {items.map((item, index) => (
          <li
            key={item.key}
            id={`${id}-${index}`}
            role="option"
            aria-selected={index === picked}
            data-picked={index === picked || undefined}
            className={cn(ROW, isFaint?.(item) && "opacity-60")}
            ref={index === picked ? (row) => row?.scrollIntoView?.({ block: "nearest" }) : undefined}
            onPointerMove={() => setPicked(index)}
            onClick={() => onPick(item)}
          >
            {children(item)}
          </li>
        ))}
      </ul>
    </>
  );
}
