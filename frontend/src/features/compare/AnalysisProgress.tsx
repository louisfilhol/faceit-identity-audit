// SPDX-License-Identifier: AGPL-3.0-only
import type { IngestJob } from "@/api/types";

/** What the server is doing with a demo, in words. */
function describe(job: IngestJob | undefined): string {
  if (!job) return "Opening the file…";
  const { phase, total, current, players } = job.progress;
  if (job.status === "queued") {
    return "Waiting its turn. Demos are analysed one at a time.";
  }
  if (phase === "extracting" || total === 0) return "Looking for voices…";
  const speaking = players.find((p) => p.status === "running")?.nickname;
  const count = `player ${Math.min(current + 1, total)} of ${total}`;
  return speaking
    ? `Listening to ${speaking}, ${count}`
    : `Listening to ${count}`;
}

export function AnalysisProgress({
  fileName,
  job,
  onCancel,
}: {
  fileName: string;
  job: IngestJob | undefined;
  onCancel: () => void;
}) {
  const percent = Math.round(job?.progress.percent ?? 0);
  return (
    <div className="slot-box">
      <p className="file-name">{fileName}</p>
      <progress max={100} value={percent} aria-label={`Analysing ${fileName}`}>
        {percent}%
      </progress>
      <p role="status">{describe(job)}</p>
      <p className="soft">
        This can take a few minutes. You can use the rest of the app meanwhile.
      </p>
      <button type="button" className="text-button" onClick={onCancel}>
        Choose another demo instead
      </button>
    </div>
  );
}
