// SPDX-License-Identifier: AGPL-3.0-only
import type { Comparison } from "@/api/types";
import { compareRecordings } from "./library";

/** What is real and what is invented in a comparison of demo mode, with the
 * attribution required by the licence of the clips (clips/clips.json). */
export function SampleNote({
  comparison: { a, b },
}: {
  comparison: Comparison;
}) {
  const { measuredPairs, pairScores } = compareRecordings(a, b);
  return (
    <p className="soft sample-note">
      {measuredPairs === 0 ? (
        <strong>
          This result is invented, to show what such an answer looks like.{" "}
        </strong>
      ) : measuredPairs < pairScores.length ? (
        <strong>
          {a.has_clip && b.has_clip
            ? "The app really compared the two voices you can play. The result of the demo you added is invented."
            : "Part of this result is invented: only recordings you can play were really compared."}{" "}
        </strong>
      ) : (
        "The app really compared these two voices. "
      )}
      {a.has_clip || b.has_clip ? (
        <>
          Every voice you can play is someone reading an audiobook, from{" "}
          <a href="https://www.openslr.org/12">LibriSpeech</a> by V. Panayotov,
          G. Chen, D. Povey and S. Khudanpur (
          <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>),
          shortened, made noisier and compressed to sound like voice chat.
        </>
      ) : null}
    </p>
  );
}
