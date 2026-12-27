import { stageLabel } from "./stageConfig";
import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import {
  type ChangeEvent,
  type ClipboardEvent,
  type FormEvent,
  useCallback,
  useEffect,
  useRef,
} from "react";
import { ImageIcon, XIcon } from "lucide-react";
import type { BoardStage, ImageAttachment, ModelProfileView } from "../../types";
import { EMPTY_SELECT_VALUE, fromSelectValue, toSelectValue } from "../../lib/selectValues";
import { BrowserConsentField } from "../shared/BrowserConsentField";
import { FieldHint } from "../shared/FieldHint";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { FormDialog } from "../ui/form-dialog";
import {
  Field,
  FieldError,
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
import { Textarea } from "../ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

export type PendingTaskImage = {
  id: string;
  file: File;
  previewUrl: string;
};

export type EditableTask = {
  taskId?: string;
  title: string;
  prompt: string;
  stage: string;
  allowBrowserUse: boolean;
  projectDir: string;
  sessionId: string;
  profileId: string;
  imageAttachments: ImageAttachment[];
  imageFiles: PendingTaskImage[];
  imageError?: string | null;
};

const SUPPORTED_IMAGE_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/heic",
  "image/heif",
]);
const SUPPORTED_IMAGE_EXTENSIONS = [
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".heic",
  ".heif",
];

type ImageFileInput = HTMLInputElement & {
  showPicker?: () => void;
};

function imageFingerprint(file: File): string {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

function isSupportedImageFile(file: File): boolean {
  if (SUPPORTED_IMAGE_TYPES.has(file.type.toLowerCase())) {
    return true;
  }
  const name = file.name.toLowerCase();
  return SUPPORTED_IMAGE_EXTENSIONS.some((extension) => name.endsWith(extension));
}

function formatBytes(byteCount: number): string {
  return msg("common.kb", { value0: Math.max(1, Math.round(byteCount / 1024)) });
}

export function TaskModal({
  task,
  boardStages,
  profiles,
  isSaving,
  onChange,
  onSave,
  onClose,
}: {
  task: EditableTask;
  boardStages: BoardStage[];
  profiles: ModelProfileView[];
  isSaving: boolean;
  onChange: (updates: Partial<EditableTask>) => void;
  onSave: (event: FormEvent<HTMLFormElement>) => void;
  onClose: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const titleId = "task-form-title";
  const promptId = "task-form-prompt";
  const stageId = "task-form-stage";
  const profileId = "task-form-profile";
  const imageInputRef = useRef<ImageFileInput>(null);
  const pendingImagesRef = useRef<PendingTaskImage[]>(task.imageFiles);
  const selectedProfile = task.profileId
    ? profiles.find((profile) => profile.id === task.profileId)
    : null;
  const selectedProfileDoesNotSupportImages =
    Boolean(selectedProfile) && !selectedProfile?.resolved_runtime.supports_image_inputs;
  const hasImages = task.imageAttachments.length > 0 || task.imageFiles.length > 0;

  useEffect(() => {
    pendingImagesRef.current = task.imageFiles;
  }, [task.imageFiles]);

  useEffect(() => {
    return () => {
      for (const image of pendingImagesRef.current) {
        URL.revokeObjectURL(image.previewUrl);
      }
    };
  }, []);

  const appendFiles = useCallback(
    (files: File[]) => {
      const supportedFiles = files.filter(isSupportedImageFile);
      if (supportedFiles.length === 0) {
        onChange({
          imageError: msg("common.onlyPNGJPEGWEBPHEICAndHEIF"),
        });
        return;
      }
      const existing = new Set([
        ...task.imageFiles.map((image) => imageFingerprint(image.file)),
        ...task.imageAttachments.map(
          (attachment) => `${attachment.name}:${attachment.byte_count}`,
        ),
      ]);
      const additions = supportedFiles
        .filter((file) => {
          const fingerprint = imageFingerprint(file);
          if (existing.has(fingerprint)) return false;
          existing.add(fingerprint);
          return true;
        })
        .map((file) => ({
          id: `task-image-${crypto.randomUUID()}`,
          file,
          previewUrl: URL.createObjectURL(file),
        }));
      if (additions.length === 0) {
        onChange({ imageError: null });
        return;
      }
      onChange({
        imageFiles: [...task.imageFiles, ...additions],
        imageError: null,
      });
    },
    [msg, onChange, task.imageAttachments, task.imageFiles],
  );

  const handleImageInput = (event: ChangeEvent<HTMLInputElement>) => {
    appendFiles(event.target.files ? Array.from(event.target.files) : []);
    event.target.value = "";
  };

  const handlePromptPaste = (event: ClipboardEvent<HTMLTextAreaElement>) => {
    const files = Array.from(event.clipboardData.items)
      .filter((item) => item.kind === "file" && item.type.startsWith("image/"))
      .map((item) => item.getAsFile())
      .filter((file): file is File => file !== null);

    if (files.length === 0) return;

    event.preventDefault();
    appendFiles(files);
  };

  const openImagePicker = () => {
    const input = imageInputRef.current;
    if (!input || isSaving) return;
    if (typeof input.showPicker === "function") {
      input.showPicker();
      return;
    }
    input.click();
  };

  const removeExistingImage = (uploadId: string) => {
    onChange({
      imageAttachments: task.imageAttachments.filter(
        (attachment) => attachment.upload_id !== uploadId,
      ),
      imageError: null,
    });
  };

  const removePendingImage = (imageId: string) => {
    const target = task.imageFiles.find((image) => image.id === imageId);
    if (target) URL.revokeObjectURL(target.previewUrl);
    onChange({
      imageFiles: task.imageFiles.filter((image) => image.id !== imageId),
      imageError: null,
    });
  };

  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={task.taskId ? msg("board.editTask") : msg("common.newTask")}
      onSubmit={onSave}
      isPending={isSaving}
      primaryAction={{ label: task.taskId ? msg("common.saveChanges") : msg("common.createTask"), pendingLabel: msg("common.saving") }}
      onCancel={onClose}
    >
      <input
            ref={imageInputRef}
            type="file"
            name="task-image-upload"
              accept="image/png,image/jpeg,image/webp,image/heic,image/heif,.heic,.heif"
            multiple
            hidden
            onChange={handleImageInput}
          />
          <FieldGroup>
              <Field>
                <FieldLabel htmlFor={titleId}>{msg("common.title")}</FieldLabel>
                <Input
                  id={titleId}
                 
                  value={task.title}
                  onChange={(e) => onChange({ title: e.target.value })}
                  required
                  autoFocus
                />
              </Field>

              <Field>
                <FieldLabel htmlFor={promptId}>{msg("common.prompt")}</FieldLabel>
                <Textarea
                  id={promptId}
                 
                  value={task.prompt}
                  onChange={(e) => onChange({ prompt: e.target.value })}
                  onPaste={handlePromptPaste}
                  required
                />
              </Field>

              <Field>
                <div className="flex items-center gap-1">
                  <FieldLabel>{msg("board.imageAttachments")}</FieldLabel>
                  <FieldHint label={msg("board.imageAttachments")}>
                    {msg("board.pngJPEGWEBPHEICOrHEIFYou")}
                  </FieldHint>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={openImagePicker}
                    disabled={isSaving}
                  >
                    <ImageIcon data-icon="inline-start" />
                    {msg("board.addImages")}
                  </Button>
                </div>
                {hasImages ? (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="list" aria-label={msg("board.taskImageAttachments")}>
                    {task.imageAttachments.map((attachment) => (
                      <div key={attachment.upload_id} role="listitem" className="flex min-w-0 items-center gap-3 rounded-lg border border-border p-2">
                        <img
                          src={attachment.preview_url}
                          alt={attachment.name}
                          className="size-12 shrink-0 rounded-md object-cover"
                        />
                        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <span className="truncate text-sm font-medium">
                                {attachment.name}
                              </span>
                            </TooltipTrigger>
                            <TooltipContent>{attachment.name}</TooltipContent>
                          </Tooltip>
                          <span className="text-xs text-muted-foreground">
                            {formatBytes(attachment.byte_count)}
                          </span>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => removeExistingImage(attachment.upload_id)}
                          aria-label={msg("common.remove", { value0: attachment.name })}
                          disabled={isSaving}
                        >
                          <XIcon aria-hidden="true" />
                        </Button>
                      </div>
                    ))}
                    {task.imageFiles.map((image) => (
                      <div key={image.id} role="listitem" className="flex min-w-0 items-center gap-3 rounded-lg border border-border p-2">
                        <img
                          src={image.previewUrl}
                          alt={image.file.name}
                          className="size-12 shrink-0 rounded-md object-cover"
                        />
                        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <span className="truncate text-sm font-medium">
                                {image.file.name}
                              </span>
                            </TooltipTrigger>
                            <TooltipContent>{image.file.name}</TooltipContent>
                          </Tooltip>
                          <span className="text-xs text-muted-foreground">
                            {formatBytes(image.file.size)} {msg("shared.pending")}
                          </span>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => removePendingImage(image.id)}
                          aria-label={msg("common.remove", { value0: image.file.name })}
                          disabled={isSaving}
                        >
                          <XIcon aria-hidden="true" />
                        </Button>
                      </div>
                    ))}
                  </div>
                ) : null}
                {task.imageError ? (
                  <FieldError>{task.imageError}</FieldError>
                ) : null}
                {selectedProfileDoesNotSupportImages && hasImages ? (
                  <Alert variant="destructive">
                    <AlertDescription>
                      {msg("board.theSelectedProfileRuntimeDoesNotSupport")}
                    </AlertDescription>
                  </Alert>
                ) : null}
              </Field>

              <Field>
                <FieldLabel htmlFor={stageId}>{msg("board.stage")}</FieldLabel>
                <Select
                  value={task.stage}
                  onValueChange={(value) => onChange({ stage: value })}
                >
                  <SelectTrigger id={stageId}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                  {boardStages.map((stage) => (
                    <SelectItem key={stage.id} value={stage.id}>
                      {stageLabel(stage)}
                    </SelectItem>
                  ))}
                  </SelectContent>
                </Select>
              </Field>

              <Field>
                <FieldLabel htmlFor={profileId}>{msg("board.profileOverride")}</FieldLabel>
                <Select
                  value={toSelectValue(task.profileId)}
                  onValueChange={(value) =>
                    onChange({ profileId: fromSelectValue(value) })
                  }
                >
                  <SelectTrigger id={profileId}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                  <SelectItem value={EMPTY_SELECT_VALUE}>{msg("board.useStageDefaultRuntime")}</SelectItem>
                  {profiles.map((profile) => (
                    <SelectItem key={profile.id} value={profile.id}>
                      {profile.name}
                    </SelectItem>
                  ))}
                  </SelectContent>
                </Select>
              </Field>
              <BrowserConsentField checked={task.allowBrowserUse} onChange={(allowBrowserUse) => onChange({ allowBrowserUse })} />
            </FieldGroup>
    </FormDialog>
  );
}
