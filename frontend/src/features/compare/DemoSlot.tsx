// SPDX-License-Identifier: AGPL-3.0-only
import type { Demo } from "@/api/types";
import { AddedDemos, describeDemo } from "./AddedDemos";
import { AnalysisProgress } from "./AnalysisProgress";
import { DropZone } from "./DropZone";
import { useDemoUpload } from "./useDemoUpload";

/** One place for one demo: empty, being analysed, failed, or filled. */
export function DemoSlot({
  slot,
  title,
  tone,
  chosen,
  demos = [],
  onChange,
  onExtraFile,
}: {
  /** Names the upload, so that it is found again after leaving the screen. */
  slot: string;
  title: string;
  /** Blue is player 1, gold is player 2, everywhere in the app. */
  tone: "blue" | "gold" | "plain";
  chosen?: Demo;
  /** Demos offered below the drop zone. */
  demos?: Demo[];
  onChange: (demoId: number | undefined) => void;
  /** When two files are dropped at once. */
  onExtraFile?: (file: File) => void;
}) {
  const { view, start, clear } = useDemoUpload(slot, onChange);

  const onFiles = ([first, second]: File[]) => {
    if (first) start(first);
    if (second) onExtraFile?.(second);
  };

  return (
    <section className={`slot ${tone}`} aria-label={title}>
      {view.state === "working" ? (
        <AnalysisProgress
          fileName={view.fileName}
          job={view.job}
          onCancel={clear}
        />
      ) : chosen ? (
        <div className="slot-box chosen">
          <p className="drop-title">{title}</p>
          <p className="file-name">{chosen.name}</p>
          <p className="soft">{describeDemo(chosen)}</p>
          <button
            type="button"
            className="text-button"
            aria-label={`Change ${title.toLowerCase()}`}
            onClick={() => onChange(undefined)}
          >
            Change
          </button>
        </div>
      ) : (
        <>
          {view.state === "failed" ? (
            <div className="slot-error" role="alert">
              <p>
                <strong className="file-name">{view.fileName}</strong> could not
                be added.
              </p>
              <p>{view.message}</p>
            </div>
          ) : null}
          <DropZone title={title} onFiles={onFiles} />
          <AddedDemos
            demos={demos}
            onPick={(demoId) => {
              clear();
              onChange(demoId);
            }}
          />
        </>
      )}
    </section>
  );
}
