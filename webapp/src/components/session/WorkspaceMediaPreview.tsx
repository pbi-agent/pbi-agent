import { useTranslation } from "react-i18next";
import { useContext, useState } from "react";
import { workspaceMediaUrl } from "../../api";
import { Alert, AlertDescription } from "../ui/alert";
import { Button } from "../ui/button";
import { WorkspaceRootContext } from "./workspaceFileLinks";

type MediaKind = "image" | "video" | "audio";

export function workspaceMediaKind(path: string): MediaKind | null {
  if (/\.(png|jpe?g|gif|webp|bmp|avif|svg|ico)$/i.test(path)) return "image";
  if (/\.(mp4|m4v|webm|ogv|mov)$/i.test(path)) return "video";
  if (/\.(mp3|wav|m4a|aac|flac|opus|oga|ogg|weba)$/i.test(path)) return "audio";
  return null;
}

export function WorkspaceMediaPreview({ path, kind }: { path: string; kind: MediaKind }) {
  const { t: msg } = useTranslation("ui");
  const [failed, setFailed] = useState(false);
  const [actualSize, setActualSize] = useState(false);
  const src = workspaceMediaUrl(useContext(WorkspaceRootContext), path);
  const onError = () => setFailed(true);

  if (failed) {
    return (
      <Alert>
        <AlertDescription>{msg("shared.mediaError", { kind: msg(`shared.${kind}`) })}</AlertDescription>
      </Alert>
    );
  }

  if (kind === "image") {
    return (
      <div className="flex min-h-0 flex-1 flex-col gap-2">
        <div className="flex min-h-0 flex-1 overflow-auto">
          <img
            src={src}
            alt={path}
            onError={onError}
            className={actualSize ? "m-auto max-w-none shrink-0" : "m-auto max-h-full max-w-full object-contain"}
          />
        </div>
        <Button size="sm" variant="outline" className="self-center" onClick={() => setActualSize(!actualSize)}>
          {actualSize ? msg("session.fitToPanel") : msg("session.actualSize")}
        </Button>
      </div>
    );
  }

  const player = { src, controls: true, preload: "metadata", "aria-label": path, onError };
  return kind === "video" ? (
    <video {...player} playsInline className="min-h-0 w-full flex-1 object-contain" />
  ) : (
    <audio {...player} className="my-auto w-full" />
  );
}
