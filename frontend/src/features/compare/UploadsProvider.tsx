// SPDX-License-Identifier: AGPL-3.0-only
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { uploadDemo } from "@/api/voice";
import { UploadsContext, type Upload } from "./uploadsContext";

const STORAGE_KEY = "demo-uploads";
const DEMO_FILE = /\.dem(\.zst|\.gz)?$/i;

type Uploads = Record<string, Upload>;

function loadUploads(): Uploads {
  try {
    return JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "{}") as Uploads;
  } catch {
    return {};
  }
}

/** Survives a reload: only analyses the server is still working on. */
function saveUploads(uploads: Uploads): void {
  const running = Object.entries(uploads).filter(
    ([, upload]) => upload.state === "analysing",
  );
  try {
    sessionStorage.setItem(
      STORAGE_KEY,
      JSON.stringify(Object.fromEntries(running)),
    );
  } catch {
    // Storage is blocked: uploads work, but a reload forgets them.
  }
}

/** Keeps demos being added alive while the user visits other screens. */
export function UploadsProvider({ children }: { children: ReactNode }) {
  const [uploads, setUploads] = useState<Uploads>(loadUploads);
  /** Newest attempt per slot; the answer to an abandoned one is ignored. */
  const attempts = useRef(new Map<string, number>());

  useEffect(() => saveUploads(uploads), [uploads]);

  const nextAttempt = useCallback((slot: string) => {
    const attempt = (attempts.current.get(slot) ?? 0) + 1;
    attempts.current.set(slot, attempt);
    return attempt;
  }, []);

  const start = useCallback(
    (slot: string, file: File) => {
      const attempt = nextAttempt(slot);
      const fileName = file.name;
      const set = (upload: Upload) => {
        if (attempts.current.get(slot) !== attempt) return;
        setUploads((current) => ({ ...current, [slot]: upload }));
      };
      if (!DEMO_FILE.test(fileName)) {
        set({
          state: "failed",
          fileName,
          message:
            "This isn’t a CS2 demo. Choose a file whose name ends in .dem, .dem.zst or .dem.gz.",
        });
        return;
      }
      set({ state: "sending", fileName });
      uploadDemo(file).then(
        ({ job_id }) => set({ state: "analysing", fileName, jobId: job_id }),
        (error: Error) =>
          set({ state: "failed", fileName, message: error.message }),
      );
    },
    [nextAttempt],
  );

  const clear = useCallback(
    (slot: string) => {
      nextAttempt(slot);
      setUploads(({ [slot]: _removed, ...rest }) => rest);
    },
    [nextAttempt],
  );

  const api = useMemo(
    () => ({ uploads, start, clear }),
    [uploads, start, clear],
  );
  return (
    <UploadsContext.Provider value={api}>{children}</UploadsContext.Provider>
  );
}
