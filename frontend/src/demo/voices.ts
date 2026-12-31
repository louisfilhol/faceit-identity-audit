// SPDX-License-Identifier: AGPL-3.0-only
/** Voices of the invented players.
 *
 * The clips come from LibriSpeech, and the scores between them were measured
 * by the application itself (clips/clips.json). Players without a clip have
 * an invented score.
 */

import type { Confidence, Verdict } from "@/api/types";
import clipData from "./clips/clips.json";
import speakerA1 from "./clips/speaker-a-1.mp3";
import speakerA2 from "./clips/speaker-a-2.mp3";
import speakerB from "./clips/speaker-b.mp3";
import speakerC from "./clips/speaker-c.mp3";

const CLIP_URLS: Record<string, string> = {
  "speaker-a-1.mp3": speakerA1,
  "speaker-a-2.mp3": speakerA2,
  "speaker-b.mp3": speakerB,
  "speaker-c.mp3": speakerC,
};

/** Limits of the application for one demo per player. Verdicts and positions
 * of the whole demo follow from these four numbers, as they do on the server
 * (voice-identity-linker/core/decision_limits.py). */
const LIMITS = {
  scaleStart: -0.1,
  differentBelow: 0.25,
  sameFrom: 0.4,
  scaleEnd: 0.9,
};

/** The nickname names the voice: the same clip is the same recording. */
const CLIP_OF: Record<string, string> = {
  kestrel: "speaker-a-1.mp3",
  nightjar: "speaker-a-2.mp3",
  mothwing: "speaker-b.mp3",
  osprey: "speaker-c.mp3",
};

const INVENTED_SCORES: Record<string, number> = {
  "kestrel paperkite": 0.33,
  "fieldfare osprey": 0.18,
};
const OTHER_SCORE = 0.12;

export function clipOf(nickname: string): string | null {
  return CLIP_URLS[CLIP_OF[nickname] ?? ""] ?? null;
}

export function scoreOf(a: string, b: string): number {
  if (a === b) return clipData.typical.same_speaker_median;
  const measured = clipData.pairs.find(
    (pair) =>
      (pair.a === CLIP_OF[a] && pair.b === CLIP_OF[b]) ||
      (pair.a === CLIP_OF[b] && pair.b === CLIP_OF[a]),
  );
  return (
    measured?.score ?? INVENTED_SCORES[[a, b].sort().join(" ")] ?? OTHER_SCORE
  );
}

export function verdictOf(score: number): Verdict {
  if (score < LIMITS.differentBelow) return "different";
  return score >= LIMITS.sameFrom ? "same" : "unclear";
}

export function confidenceOf(score: number): Confidence {
  return verdictOf(score) === "unclear" ? "low" : "medium";
}

/** Where a score falls on the scale: the zones end at 0.4 and 0.6. */
export function positionOf(score: number): number {
  const { scaleStart, differentBelow, sameFrom, scaleEnd } = LIMITS;
  const between = (from: number, to: number) => (score - from) / (to - from);
  switch (verdictOf(score)) {
    case "different":
      return Math.max(0, 0.4 * between(scaleStart, differentBelow));
    case "unclear":
      return 0.4 + 0.2 * between(differentBelow, sameFrom);
    case "same":
      return Math.min(1, 0.6 + 0.4 * between(sameFrom, scaleEnd));
  }
}

export const limits = {
  different_below: LIMITS.differentBelow,
  same_from: LIMITS.sameFrom,
};
