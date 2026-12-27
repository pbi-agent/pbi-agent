import { msg } from "@/i18n";
import { useCallback, useEffect, useRef, useState } from "react";

export type PendingImage = {
  id: string;
  file: File;
  previewUrl: string;
  source: "picker" | "clipboard";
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

export function useComposerImages(
  supportsImageInputs: boolean,
  textareaRef: React.RefObject<HTMLTextAreaElement | null>,
  setAttachmentMessage: (message: string | null) => void,
) {
  const [previewIndex, setPreviewIndex] = useState<number | null>(null);
  const [pendingImages, setPendingImages] = useState<PendingImage[]>([]);
  const pendingImagesRef = useRef<PendingImage[]>([]);

  const appendFiles = useCallback(
    /** Returns the ids of the files that were added. */
    (files: File[], source: PendingImage["source"]): string[] => {
      if (source === "clipboard" && !supportsImageInputs) {
        setAttachmentMessage(msg("session.theCurrentProviderDoesNotSupportImage"));
        return [];
      }

      const nextFiles = source === "picker" ? files : files.filter(isSupportedImageFile);
      if (nextFiles.length === 0) {
        setAttachmentMessage(
          msg("common.onlyPNGJPEGWEBPHEICAndHEIF"),
        );
        return [];
      }

      const seen = new Set(pendingImagesRef.current.map((item) => imageFingerprint(item.file)));
      const additions = nextFiles
        .filter((file) => {
          const fingerprint = imageFingerprint(file);
          if (seen.has(fingerprint)) {
            return false;
          }
          seen.add(fingerprint);
          return true;
        })
        .map((file) => ({
          id: `${source}-${crypto.randomUUID()}`,
          file,
          previewUrl: isSupportedImageFile(file) ? URL.createObjectURL(file) : "",
          source,
        }));
      setPendingImages((current) => [...current, ...additions]);
      setAttachmentMessage(null);
      return additions.map((item) => item.id);
    },
    [supportsImageInputs, setAttachmentMessage],
  );

  useEffect(() => {
    pendingImagesRef.current = pendingImages;
  }, [pendingImages]);

  useEffect(() => {
    return () => {
      for (const image of pendingImagesRef.current) {
        if (image.previewUrl) URL.revokeObjectURL(image.previewUrl);
      }
    };
  }, []);

  const clearPendingImages = useCallback(() => {
    setPreviewIndex(null);
    setPendingImages((current) => {
      for (const image of current) {
        if (image.previewUrl) URL.revokeObjectURL(image.previewUrl);
      }
      return [];
    });
  }, []);

  const removePendingImages = useCallback((imageIds: string[]) => {
    setPendingImages((current) => {
      const removed = current.filter((image) => imageIds.includes(image.id));
      if (removed.length === 0) return current;
      for (const image of removed) {
        if (image.previewUrl) URL.revokeObjectURL(image.previewUrl);
      }
      return current.filter((image) => !imageIds.includes(image.id));
    });
  }, []);

  const removePendingImage = useCallback((imageId: string) => {
    textareaRef.current?.focus();
    removePendingImages([imageId]);
  }, [removePendingImages, textareaRef]);

  return {
    pendingImages, previewIndex, setPreviewIndex, appendFiles, clearPendingImages, removePendingImage, removePendingImages,
  };
}
