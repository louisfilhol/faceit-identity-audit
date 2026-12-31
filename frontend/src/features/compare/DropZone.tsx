// SPDX-License-Identifier: AGPL-3.0-only
import { useState, type DragEvent } from "react";
import { isDemoMode } from "@/demo/demoMode";
import { sampleDemoFile } from "@/demo/sampleDemo";
import { useHealth } from "@/layout/useHealth";

const ACCEPTED = ".dem,.zst,.gz";

/** Where a demo is dropped, or picked with a click or the keyboard. */
export function DropZone({
  title,
  onFiles,
}: {
  title: string;
  onFiles: (files: File[]) => void;
}) {
  const [over, setOver] = useState(false);
  const { voiceProblem } = useHealth();

  // <VoiceProblem> says why, once for the whole screen.
  if (voiceProblem) {
    return (
      <div className="drop-zone closed">
        <span className="drop-title">{title}</span>
        <span>Adding demos is off</span>
      </div>
    );
  }

  // The public demo has no server to read a file with.
  if (isDemoMode()) {
    return (
      <button
        type="button"
        className="drop-zone"
        onClick={() => onFiles([sampleDemoFile()])}
      >
        <span className="drop-title">{title}</span>
        <span>Add a sample file and watch it being analysed</span>
      </button>
    );
  }

  const onDrag = (isOver: boolean) => (event: DragEvent) => {
    event.preventDefault();
    setOver(isOver);
  };

  return (
    <label
      className={over ? "drop-zone over" : "drop-zone"}
      onDragEnter={onDrag(true)}
      onDragOver={onDrag(true)}
      onDragLeave={onDrag(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        const files = [...event.dataTransfer.files];
        if (files.length > 0) onFiles(files);
      }}
    >
      <span className="drop-title">{title}</span>
      <span>{over ? "Drop it here" : "Drag the file here, or click"}</span>
      <input
        type="file"
        accept={ACCEPTED}
        className="visually-hidden"
        onChange={(event) => {
          const files = [...(event.target.files ?? [])];
          // Lets the same file be picked again after a failure.
          event.target.value = "";
          if (files.length > 0) onFiles(files);
        }}
      />
    </label>
  );
}
