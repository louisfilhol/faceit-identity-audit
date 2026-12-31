// SPDX-License-Identifier: AGPL-3.0-only
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { isNotFound } from "@/api/client";
import { fetchIngestJob } from "@/api/voice";
import type { IngestJob } from "@/api/types";
import { useVoiceDataChanged } from "./queries";
import { useUploads } from "./uploadsContext";

const POLL_EVERY_MS = 1000;

/** What a drop zone shows about the demo being added in it. */
export type UploadView =
  | { state: "none" }
  | { state: "failed"; fileName: string; message: string }
  | {
      state: "working";
      fileName: string;
      /** Undefined while the file is on its way to the server. */
      job: IngestJob | undefined;
    };

function isOver(job: IngestJob | undefined): boolean {
  return job?.status === "completed" || job?.status === "failed";
}

/** Follows the demo added in `slot`. `onReady` gets its id once analysed. */
export function useDemoUpload(slot: string, onReady: (demoId: number) => void) {
  const { uploads, start, clear } = useUploads();
  const voiceDataChanged = useVoiceDataChanged();
  const upload = uploads[slot];
  const jobId = upload?.state === "analysing" ? upload.jobId : undefined;

  const { data: job, error } = useQuery({
    queryKey: ["ingest-job", jobId],
    queryFn: ({ signal }) => fetchIngestJob(jobId as string, signal),
    enabled: jobId !== undefined,
    retry: false,
    // Keeps asking when the server is briefly away, but not for a job it
    // no longer knows.
    refetchInterval: ({ state }) =>
      isOver(state.data) || isNotFound(state.error) ? false : POLL_EVERY_MS,
  });

  const readyDemoId =
    job?.status === "completed" ? job.result?.demo_id : undefined;
  useEffect(() => {
    if (readyDemoId === undefined) return;
    clear(slot);
    void voiceDataChanged();
    onReady(readyDemoId);
    // Only the end of the analysis matters, not new callback identities.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readyDemoId]);

  return {
    view: toView(),
    start: (file: File) => start(slot, file),
    clear: () => clear(slot),
  };

  function toView(): UploadView {
    if (!upload) return { state: "none" };
    if (upload.state === "failed") return upload;
    const { fileName } = upload;
    if (job?.status === "failed") {
      return {
        state: "failed",
        fileName,
        message: job.error ?? "The demo could not be read.",
      };
    }
    if (isNotFound(error)) {
      return {
        state: "failed",
        fileName,
        message:
          "The app was restarted before it had finished. Add the demo again.",
      };
    }
    return { state: "working", fileName, job };
  }
}
