// SPDX-License-Identifier: AGPL-3.0-only
/** The answer to a comparison, in words. A likeness is never called a proof. */

import type { Comparison } from "@/api/types";
import { formatTalkTime } from "@/lib/format";
import { nameOf } from "./playerName";

export function verdictHeadline({ verdict, confidence }: Comparison): string {
  if (verdict === "different") return "Different voices";
  if (verdict === "unclear") return "We can’t tell";
  return confidence === "low" ? "Similar voices" : "Very similar voices";
}

const SAME = {
  low: "This could be the same person.",
  medium: "This is probably the same person.",
  high: "This is very likely the same person.",
};
const DIFFERENT = {
  low: "These could be two different people.",
  medium: "These are probably two different people.",
  high: "These are very likely two different people.",
};

export function verdictSentence(comparison: Comparison): string {
  const { a, verdict, confidence, warnings } = comparison;
  if (verdict === "unclear") {
    if (warnings.includes("short_speech")) {
      return "There isn’t enough speech to tell these two voices apart.";
    }
    return "The two voices are too alike to say they are different people, and not alike enough to say they are the same one.";
  }
  if (warnings.includes("same_account")) {
    return verdict === "same"
      ? `This is ${nameOf(a)}’s account in two demos, and probably the same person talking in both.`
      : `This is ${nameOf(a)}’s account in two demos, but probably not the same person talking. Someone else may have been playing on it.`;
  }
  return (verdict === "same" ? SAME : DIFFERENT)[confidence];
}

/** What not to conclude. */
export function caution({ verdict }: Comparison): string {
  switch (verdict) {
    case "same":
      return "Sounding alike is a lead, not proof. Don’t accuse anyone because of it.";
    case "different":
      return "This isn’t proof either: another microphone or a voice changer can make one person sound like two.";
    case "unclear":
      return "Don’t conclude anything from this result alone.";
  }
}

/** What would make the answer more certain, one sentence per warning. */
export function advice({ a, b, warnings }: Comparison): string[] {
  const quietest = a.speech_sec <= b.speech_sec ? a : b;
  const once = [a, b].filter((voice) => voice.recordings === 1).map(nameOf);
  return warnings.flatMap((warning) => {
    switch (warning) {
      case "single_recording":
        // Comparing an account with itself only looks at the two demos.
        if (warnings.includes("same_account")) return [];
        return once.length === 1
          ? `Another demo where ${once[0]} talks would make it more certain.`
          : "Another demo of either player would make it more certain.";
      case "short_speech":
        return `${nameOf(quietest)} only talks for ${formatTalkTime(quietest.speech_sec)}. A demo where they talk more would help.`;
      case "same_match":
        return "Both voices come from the same match, which can make them sound more alike than they are. Compare two different matches if you can.";
      case "recordings_disagree":
        return "The demos of these players don’t all point the same way. One more demo can settle it.";
      default:
        return [];
    }
  });
}
