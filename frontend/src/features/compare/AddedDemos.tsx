// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import type { Demo } from "@/api/types";
import { formatAgo, plural } from "@/lib/format";

const SHOWN_AT_FIRST = 4;

export function describeDemo(demo: Demo): string {
  return demo.speaker_count === 0
    ? "nobody talks in it"
    : `${plural(demo.speaker_count, "player")} talking`;
}

/** Demos stored earlier, newest first. */
export function AddedDemos({
  demos,
  onPick,
}: {
  demos: Demo[];
  onPick: (demoId: number) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  if (demos.length === 0) return null;
  const shown = showAll ? demos : demos.slice(0, SHOWN_AT_FIRST);
  return (
    <div className="added-demos">
      <h2>Or use one you already added</h2>
      <ul>
        {shown.map((demo) => (
          <li key={demo.demo_id}>
            <button
              type="button"
              disabled={demo.speaker_count === 0}
              onClick={() => onPick(demo.demo_id)}
            >
              <span className="file-name">{demo.name}</span>
              <span className="soft">
                {describeDemo(demo)}, added {formatAgo(demo.created_at)}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {shown.length < demos.length ? (
        <button
          type="button"
          className="text-button"
          onClick={() => setShowAll(true)}
        >
          Show all {demos.length} demos
        </button>
      ) : null}
    </div>
  );
}
