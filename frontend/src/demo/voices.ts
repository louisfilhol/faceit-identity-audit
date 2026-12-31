// SPDX-License-Identifier: AGPL-3.0-only
/** Voices of the invented players.
 *
 * Four recordings have a clip from LibriSpeech, and the scores between them
 * were measured by the application itself (clips/clips.json). Every other
 * score is invented, and the page says so (SampleNote.tsx).
 */

import type { Confidence, Verdict } from "@/api/types";
import clipData from "./clips/clips.json";
import speakerA1 from "./clips/speaker-a-1.mp3";
import speakerA2 from "./clips/speaker-a-2.mp3";
import speakerB from "./clips/speaker-b.mp3";
import speakerC from "./clips/speaker-c.mp3";

/** Limits of the application from 30 seconds of speech. Verdicts and positions
 * of the whole demo follow from these four numbers, as they do on the server
 * (voice-identity-linker/core/decision_limits.py). */
const LIMITS = {
  scaleStart: -0.1,
  differentBelow: 0.35,
  sameFrom: 0.59,
  scaleEnd: 0.9,
};

/** One player heard in one demo. */
export interface Heard {
  nickname: string;
  demo_id: number;
}

/** Recordings with a clip, by nickname and demo. */
const CLIPS: Record<string, { file: string; url: string }> = {
  "kestrel 1": { file: "speaker-a-1.mp3", url: speakerA1 },
  "nightjar 2": { file: "speaker-a-2.mp3", url: speakerA2 },
  "mothwing 2": { file: "speaker-b.mp3", url: speakerB },
  "osprey 1": { file: "speaker-c.mp3", url: speakerC },
};

export const playersWithClip = Object.keys(CLIPS).map(
  (key) => key.split(" ")[0] ?? "",
);

const INVENTED_SCORES: Record<string, number> = {
  "kestrel nightjar": 0.79,
  "kestrel paperkite": 0.47,
  "fieldfare osprey": 0.18,
};
const INVENTED_SAME_PLAYER = 0.8;
const INVENTED_OTHERS = 0.12;

const clipFor = ({ nickname, demo_id }: Heard) =>
  CLIPS[`${nickname} ${demo_id}`];

export function clipOf(heard: Heard): string | null {
  return clipFor(heard)?.url ?? null;
}

/** The score the application gave to two clips, if both exist. */
function measuredScore(a: Heard, b: Heard): number | undefined {
  const files = [clipFor(a)?.file, clipFor(b)?.file];
  return clipData.pairs.find(
    (pair) => files.includes(pair.a) && files.includes(pair.b),
  )?.score;
}

export function isMeasured(a: Heard, b: Heard): boolean {
  return measuredScore(a, b) !== undefined;
}

export function scoreOf(a: Heard, b: Heard): number {
  const names = [a.nickname, b.nickname].sort().join(" ");
  return (
    measuredScore(a, b) ??
    (a.nickname === b.nickname
      ? INVENTED_SAME_PLAYER
      : (INVENTED_SCORES[names] ?? INVENTED_OTHERS))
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
