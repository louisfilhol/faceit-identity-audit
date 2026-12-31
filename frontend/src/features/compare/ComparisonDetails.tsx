// SPDX-License-Identifier: AGPL-3.0-only
import type { ComparedVoice, Comparison } from "@/api/types";
import { formatTalkTime } from "@/lib/format";
import { nameOf } from "./playerName";

function VoiceDetails({ voice }: { voice: ComparedVoice }) {
  return (
    <div>
      <dt>{nameOf(voice)}</dt>
      <dd>
        SteamID {voice.steamid}, {formatTalkTime(voice.speech_sec)} of speech in{" "}
        <span className="file-name">{voice.demo_name}</span>
      </dd>
    </div>
  );
}

/** The numbers behind the answer, for those who ask. */
export function ComparisonDetails({ comparison }: { comparison: Comparison }) {
  const { a, b, score, confidence, details } = comparison;
  const facts: [string, string][] = [
    ["Similarity score", score.toFixed(3)],
    ["Counted as different", `below ${details.different_below.toFixed(2)}`],
    ["Counted as the same", `from ${details.same_from.toFixed(2)}`],
    ["Confidence", confidence],
    [
      "Score of each pair of demos",
      details.pair_scores.map((s) => s.toFixed(3)).join(", "),
    ],
    ["Pairs of demos that agree", `${Math.round(details.agreement * 100)}%`],
    ["Speech compared", formatTalkTime(details.compared_speech_sec)],
    ["Audio preparation", details.preprocessing.join(", ") || "none"],
  ];
  return (
    <details className="technical">
      <summary>Details</summary>
      <dl>
        <VoiceDetails voice={a} />
        <VoiceDetails voice={b} />
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
