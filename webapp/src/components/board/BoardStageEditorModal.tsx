import { useEffect, useState, type FormEvent } from "react";
import { ArrowDownIcon, ArrowUpIcon, PlusIcon, Trash2Icon } from "lucide-react";
import type { BoardStage, CommandView, ModelProfileView } from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import { Button } from "../ui/button";
import { FormDialog } from "../ui/form-dialog";
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "../ui/field";
import { Input } from "../ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { Switch } from "../ui/switch";
import { type EditableBoardStage, toEditableBoardStages } from "./stageConfig";

const BACKLOG_STAGE_ID = "backlog";
const DONE_STAGE_ID = "done";

function isFixedStage(stageId: string): boolean {
  return stageId === BACKLOG_STAGE_ID || stageId === DONE_STAGE_ID;
}

function buildInitialItems(
  stages: BoardStage[],
  startWithNewStage: boolean,
): EditableBoardStage[] {
  const items = toEditableBoardStages(stages);
  if (!startWithNewStage) {
    return items;
  }
  const nextStage: EditableBoardStage = {
    id: "",
    name: "",
    profile_id: "",
    command_id: "",
    auto_start: false,
  };
  const doneIndex = items.findIndex((item) => item.id === DONE_STAGE_ID);
  if (doneIndex === -1) {
    return [...items, nextStage];
  }
  const nextItems = [...items];
  nextItems.splice(doneIndex, 0, nextStage);
  return nextItems;
}

export function BoardStageEditorModal({
  stages,
  profiles,
  commands,
  startWithNewStage = false,
  isSaving,
  onSave,
  onClose,
}: {
  stages: BoardStage[];
  profiles: ModelProfileView[];
  commands: CommandView[];
  startWithNewStage?: boolean;
  isSaving: boolean;
  onSave: (stages: EditableBoardStage[]) => Promise<void>;
  onClose: () => void;
}) {
  const [items, setItems] = useState<EditableBoardStage[]>(() =>
    buildInitialItems(stages, startWithNewStage),
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setItems(buildInitialItems(stages, startWithNewStage));
  }, [stages, startWithNewStage]);

  const updateItem = (index: number, updates: Partial<EditableBoardStage>) => {
    setItems((current) => current.map((item, itemIndex) => (
      itemIndex === index ? { ...item, ...updates } : item
    )));
  };

  const moveItem = (index: number, direction: -1 | 1) => {
    setItems((current) => {
      if (isFixedStage(current[index]?.id ?? "")) return current;
      const targetIndex = index + direction;
      if (targetIndex < 0 || targetIndex >= current.length) return current;
      if (isFixedStage(current[targetIndex]?.id ?? "")) return current;
      const next = [...current];
      const [item] = next.splice(index, 1);
      next.splice(targetIndex, 0, item);
      return next;
    });
  };

  const addStage = () => {
    setItems((current) => {
      const nextStage: EditableBoardStage = {
        id: "",
        name: "",
        profile_id: "",
        command_id: "",
        auto_start: false,
      };
      const doneIndex = current.findIndex((item) => item.id === DONE_STAGE_ID);
      if (doneIndex === -1) return [...current, nextStage];
      const next = [...current];
      next.splice(doneIndex, 0, nextStage);
      return next;
    });
  };

  const removeStage = (index: number) => {
    setItems((current) => {
      if (isFixedStage(current[index]?.id ?? "")) return current;
      return current.filter((_, itemIndex) => itemIndex !== index);
    });
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (items.length === 0) {
      setError("Board must contain at least one stage.");
      return;
    }
    try {
      await onSave(items);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open && !isSaving) onClose();
      }}
      title="Board Stages"
      onSubmit={(event) => {
        void handleSubmit(event);
      }}
      isPending={isSaving}
      error={error}
      primaryAction={{ label: "Save Board", pendingLabel: "Saving…" }}
      onCancel={onClose}
      size="wide"
    >
      <div className="flex flex-col gap-3">
        {items.map((item, index) => {
          const fixedStage = isFixedStage(item.id);
          const fixedStageLabel = item.id === BACKLOG_STAGE_ID
            ? "Backlog stays first and never runs directly."
            : item.id === DONE_STAGE_ID
              ? "Done stays last and is archive-only."
              : null;

          return (
            <div key={`${item.id || "new"}-${index}`} data-stage-row={item.id || "new"} className="flex flex-col items-start gap-4 rounded-lg border border-border bg-muted/50 p-4 md:flex-row">
              <div className="flex gap-1 md:flex-col">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => moveItem(index, -1)}
                  disabled={index === 0 || isSaving || fixedStage}
                >
                  <ArrowUpIcon />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => moveItem(index, 1)}
                  disabled={index === items.length - 1 || isSaving || fixedStage}
                >
                  <ArrowDownIcon />
                </Button>
              </div>

              <FieldGroup className="min-w-0 flex-1">
                <Field>
                  <FieldLabel>Name</FieldLabel>
                  <Input
                    value={item.name}
                    onChange={(event) => updateItem(index, { name: event.target.value })}
                    required
                    disabled={fixedStage}
                  />
                </Field>
                {fixedStageLabel ? (
                  <FieldDescription>{fixedStageLabel}</FieldDescription>
                ) : null}

                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <Field>
                    <FieldLabel>Profile</FieldLabel>
                    <Select
                      value={toSelectValue(item.profile_id)}
                      onValueChange={(value) =>
                        updateItem(index, { profile_id: fromSelectValue(value) })
                      }
                      disabled={fixedStage}
                    >
                      <SelectTrigger
                        aria-label="Profile"
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                      <SelectItem value={EMPTY_SELECT_VALUE}>No default profile</SelectItem>
                      {profiles.map((profile) => (
                        <SelectItem key={profile.id} value={profile.id}>
                          {profile.name}
                        </SelectItem>
                      ))}
                      </SelectContent>
                    </Select>
                  </Field>

                  <Field>
                    <FieldLabel>Command</FieldLabel>
                    <Select
                      value={toSelectValue(item.command_id)}
                      onValueChange={(value) =>
                        updateItem(index, { command_id: fromSelectValue(value) })
                      }
                      disabled={fixedStage}
                    >
                      <SelectTrigger
                        aria-label="Command"
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                      <SelectItem value={EMPTY_SELECT_VALUE}>No default command</SelectItem>
                      {commands.map((command) => (
                        <SelectItem key={command.id} value={command.id}>
                          {command.name} ({command.slash_alias})
                        </SelectItem>
                      ))}
                      </SelectContent>
                    </Select>
                  </Field>
                </div>

                <Field orientation="horizontal">
                  <FieldLabel htmlFor={`stage-auto-start-${index}`}>Auto-start when a task enters this stage</FieldLabel>
                  <Switch
                    id={`stage-auto-start-${index}`}
                    checked={item.auto_start}
                    onCheckedChange={(checked) => updateItem(index, { auto_start: checked })}
                    disabled={fixedStage}
                  />
                </Field>
              </FieldGroup>

              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => removeStage(index)}
                disabled={isSaving || items.length === 1 || fixedStage}
              >
                <Trash2Icon data-icon="inline-start" />
                Remove
              </Button>
            </div>
          );
        })}
      </div>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={addStage}
          disabled={isSaving}
        >
          <PlusIcon data-icon="inline-start" />
          Add Stage
        </Button>
      </div>
    </FormDialog>
  );
}
