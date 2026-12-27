import { useTranslation } from "react-i18next";
import { useImperativeHandle, useRef, useState, type ReactNode, type Ref } from "react";
import type { FormField, InteractionForm } from "../../api-types.generated";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "../ui/accordion";
import { FieldGroup, FieldLegend, FieldSet } from "../ui/field";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";

export type LayoutHandle = { reveal: (field: FormField) => void };

/** Small enough to share a row when the report leaves the columns to us. */
const COMPACT_KINDS = new Set<FormField["kind"]>(["kpi", "metric", "progress"]);

export function InteractionLayout({ form, children, ref }: {
  form: InteractionForm;
  children: (field: FormField) => ReactNode;
  ref?: Ref<LayoutHandle>;
}) {
  const { t: msg } = useTranslation("ui");
  const groups = new Map<string, FormField[]>();
  for (const field of form.fields) {
    const name = field.group ?? "";
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name)?.push(field);
  }
  const first = form.fields[0]?.group ?? "";
  const [tab, setTab] = useState(first);
  const [expanded, setExpanded] = useState([first]);
  const nodes = useRef(new Map<string, HTMLDivElement>());
  useImperativeHandle(ref, () => ({
    reveal(field) {
      const group = field.group;
      if (group && form.layout === "tabs") setTab(group);
      if (group && form.layout === "accordion") {
        setExpanded((open) => open.includes(group) ? open : [...open, group]);
      }
      requestAnimationFrame(() => {
        const node = nodes.current.get(field.id);
        node?.scrollIntoView?.({ block: "nearest" });
        node?.querySelector<HTMLElement>('input:not([type="hidden"]), textarea, button')?.focus();
      });
    },
  }), [form.layout]);

  function grid(fields: FormField[]) {
    const auto = !form.columns && form.mode === "display";
    const columns = form.columns ?? (auto ? 3 : 1);
    const tracks = columns === 3 ? "@sm:grid-cols-2 @2xl:grid-cols-3" : columns === 2 ? "@md:grid-cols-2" : "";
    return (
      <div className="@container min-w-0">
        <div className={`grid min-w-0 grid-cols-1 gap-x-5 gap-y-5 ${tracks}`}>
          {fields.map((field) => (
            <div key={field.id} className={auto && !COMPACT_KINDS.has(field.kind) ? "col-span-full min-w-0" : "min-w-0"}
              ref={(node) => {
                if (node) nodes.current.set(field.id, node);
                else nodes.current.delete(field.id);
              }}>
              {children(field)}
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (!first) return grid(form.fields);
  const entries = Array.from(groups);
  if (form.layout === "tabs") {
    return (
      <Tabs value={tab} onValueChange={setTab}>
        <div className="overflow-x-auto">
          <TabsList aria-label={form.title || msg("session.visualSections")}>
            {entries.map(([name]) => <TabsTrigger key={name} value={name}>{name}</TabsTrigger>)}
          </TabsList>
        </div>
        {entries.map(([name, fields]) => (
          <TabsContent key={name} value={name} forceMount hidden={tab !== name}>{grid(fields)}</TabsContent>
        ))}
      </Tabs>
    );
  }
  if (form.layout === "accordion") {
    return (
      <Accordion type="multiple" value={expanded} onValueChange={setExpanded}>
        {entries.map(([name, fields]) => (
          <AccordionItem key={name} value={name}>
            <AccordionTrigger>{name}</AccordionTrigger>
            <AccordionContent>{grid(fields)}</AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    );
  }
  return (
    <FieldGroup>
      {entries.map(([name, fields]) => (
        <FieldSet key={name} className="min-w-0">
          <FieldLegend>{name}</FieldLegend>
          {grid(fields)}
        </FieldSet>
      ))}
    </FieldGroup>
  );
}
