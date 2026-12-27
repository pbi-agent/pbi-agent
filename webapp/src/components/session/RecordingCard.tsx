import { useTranslation } from "react-i18next";
import { countLabel } from "@/i18n/format";
import { DownloadIcon, PlayIcon } from "lucide-react";
import { browserRecordingUrl, browserRecordingVideoUrl } from "../../api";
import { Button } from "../ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import type { BrowserRecording } from "./browserWork";

export function RecordingCard({ recording }: { recording: BrowserRecording }) {
  const { t: msg } = useTranslation("ui");
  const videoUrl = browserRecordingVideoUrl(recording.id);
  return (
    <Card size="sm" role="group" aria-label={msg("session.recordingTitle", { value0: recording.title })}>
      <CardHeader>
        <CardTitle>{recording.title}</CardTitle>
        <CardDescription>
          {msg("session.recordingPrefix")} {countLabel(recording.steps, "step")}
        </CardDescription>
        <CardAction>
          <div className="flex gap-2">
            <Button asChild variant="outline" size="sm">
              <a href={browserRecordingUrl(recording.id)} target="_blank" rel="noreferrer">
                <PlayIcon data-icon="inline-start" aria-hidden="true" />
                {msg("session.replay")}
              </a>
            </Button>
            {recording.video && (
              <Button asChild variant="outline" size="sm">
                <a href={videoUrl} download={`${recording.id}.mp4`}>
                  <DownloadIcon data-icon="inline-start" aria-hidden="true" />
                  {msg("session.video")}
                </a>
              </Button>
            )}
          </div>
        </CardAction>
      </CardHeader>
      {recording.video && (
        <CardContent>
          <video
            controls
            preload="metadata"
            src={videoUrl}
            aria-label={msg("session.videoOf", { value0: recording.title })}
            className="aspect-video w-full rounded-md"
          />
        </CardContent>
      )}
    </Card>
  );
}
