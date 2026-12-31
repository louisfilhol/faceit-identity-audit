// SPDX-License-Identifier: AGPL-3.0-only
/** The demos stored in demo mode, and the comparisons made with them. As on
 * the server, every stored demo of both players counts: one score per pair. */

import type { RemovedPlayer, Speaker, VoiceRef } from "@/api/types";
import { afterTheBan, beforeTheBan, sampleDemo } from "./story";
import { isMeasured, scoreOf, type Heard } from "./voices";

export const stored = [afterTheBan, beforeTheBan];
export const removed: RemovedPlayer[] = [];

export const isRemoved = (steamid: string) =>
  removed.some((player) => player.steamid === steamid);

/** Also knows the sample demo before it is added, for reloaded addresses. */
export function findDemo(id: number) {
  const found = [...stored, sampleDemo].find((d) => d.demo.demo_id === id);
  return (
    found && {
      demo: found.demo,
      speakers: found.speakers.filter((s) => !isRemoved(s.steamid)),
    }
  );
}

type Recording = Heard & { speech_sec: number };

function recordingIn({ demo_id, steamid }: VoiceRef): Recording[] {
  const speaker = findDemo(demo_id)?.speakers.find(
    (s: Speaker) => s.steamid === steamid && s.usable,
  );
  return speaker
    ? [
        {
          nickname: speaker.nickname ?? "",
          demo_id,
          speech_sec: speaker.speech_sec,
        },
      ]
    : [];
}

function recordingsOf(voice: VoiceRef): Recording[] {
  const ids = new Set([voice.demo_id, ...stored.map((d) => d.demo.demo_id)]);
  return [...ids].flatMap((demo_id) => recordingIn({ ...voice, demo_id }));
}

const median = (values: number[]) => {
  const sorted = [...values].sort((x, y) => x - y);
  const middle = Math.floor(sorted.length / 2);
  const upper = sorted[middle] ?? 0;
  return sorted.length % 2 ? upper : ((sorted[middle - 1] ?? 0) + upper) / 2;
};

export function compareRecordings(a: VoiceRef, b: VoiceRef) {
  // One account in two demos: only the two chosen ones are compared.
  const pick = a.steamid === b.steamid ? recordingIn : recordingsOf;
  const [ofA, ofB] = [pick(a), pick(b)];
  const pairs = ofA.flatMap((x) => ofB.map((y) => [x, y] as const));
  const pairScores = pairs.map(([x, y]) => scoreOf(x, y));
  return {
    recordingsA: ofA.length,
    recordingsB: ofB.length,
    pairScores,
    score: median(pairScores),
    speechSec: median(
      pairs.map(([x, y]) => Math.min(x.speech_sec, y.speech_sec)),
    ),
    measuredPairs: pairs.filter(([x, y]) => isMeasured(x, y)).length,
  };
}
