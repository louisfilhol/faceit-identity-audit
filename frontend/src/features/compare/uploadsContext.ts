// SPDX-License-Identifier: AGPL-3.0-only
import { createContext, useContext } from "react";

/** A demo being added from one drop zone. */
export type Upload =
  | { state: "sending"; fileName: string }
  | { state: "analysing"; fileName: string; jobId: string }
  | { state: "failed"; fileName: string; message: string };

export interface UploadsApi {
  uploads: Record<string, Upload>;
  start: (slot: string, file: File) => void;
  clear: (slot: string) => void;
}

export const UploadsContext = createContext<UploadsApi | null>(null);

export function useUploads(): UploadsApi {
  const api = useContext(UploadsContext);
  if (!api) throw new Error("useUploads needs an <UploadsProvider>");
  return api;
}
