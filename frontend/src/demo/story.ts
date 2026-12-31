// SPDX-License-Identifier: AGPL-3.0-only
/** The invented people and matches of demo mode.
 *
 * kestrel got banned. Three accounts turned up in their friends' lists:
 * nightjar has the same voice, mothwing has another one, and paperkite was
 * never heard in a stored demo, so a visitor has to add one. osprey is there
 * for visitors who start a case of their own.
 */

import type { Demo, Speaker } from "@/api/types";
import { clipOf } from "./voices";

// Dates are relative to today, so that the demo never looks abandoned.
const DAY_MS = 86_400_000;
export const daysAgo = (days: number) =>
  new Date(Date.now() - days * DAY_MS).toISOString();

export interface Person {
  guid: string;
  nickname: string;
  steamid: string;
}

const people = new Map<string, Person>();

/** Creates each person the first time their nickname is used. */
export function person(nickname: string): Person {
  let found = people.get(nickname);
  if (!found) {
    const number = people.size + 1;
    found = {
      guid: `00000000-0000-4000-8000-${String(number).padStart(12, "0")}`,
      nickname,
      // Far below the first SteamID that was ever given to someone.
      steamid: `7656000000000${String(number).padStart(4, "0")}`,
    };
    people.set(nickname, found);
  }
  return found;
}

export function personBy(
  key: "guid" | "steamid",
  value: string,
): Person | undefined {
  return [...people.values()].find((p) => p[key] === value);
}

const speaker = (nickname: string, speech_sec: number): Speaker => ({
  steamid: person(nickname).steamid,
  nickname,
  speech_sec,
  usable: speech_sec >= 5,
  has_clip: clipOf(nickname) !== null,
});

interface StoredDemo {
  demo: Demo;
  speakers: Speaker[];
}

function storedDemo(
  demo_id: number,
  name: string,
  addedDaysAgo: number,
  speakers: Speaker[],
): StoredDemo {
  return {
    demo: {
      demo_id,
      name,
      created_at: daysAgo(addedDaysAgo),
      speaker_count: speakers.length,
    },
    speakers,
  };
}

export const beforeTheBan = storedDemo(1, "mirage_vs_lynx.dem", 9, [
  speaker("kestrel", 95),
  speaker("corvid", 52),
  speaker("osprey", 47),
  speaker("tanager", 31),
  speaker("wren", 3),
]);

export const afterTheBan = storedDemo(2, "inferno_vs_orbit.dem", 2, [
  speaker("nightjar", 71),
  speaker("mothwing", 58),
  speaker("lapwing", 44),
  speaker("corvid", 26),
  speaker("siskin", 4),
]);

/** Only in the list once a visitor has added it. */
export const sampleDemo = storedDemo(3, "nuke_vs_halo.dem", 0, [
  speaker("nightjar", 64),
  speaker("paperkite", 49),
  speaker("fieldfare", 38),
  speaker("tanager", 33),
  speaker("dunlin", 2),
]);

export const banned = person("kestrel");
export const sameVoice = person("nightjar");
export const otherVoice = person("mothwing");

/** Friends of osprey, for the case a visitor starts. */
export const friendsOfOsprey = [
  "corvid",
  "tanager",
  "wren",
  "lapwing",
  "dunlin",
  "siskin",
  "bittern",
  "curlew",
  "dotterel",
  "firecrest",
  "gannet",
  "goldeneye",
  "hobby_",
  "jackdaw",
  "linnet",
  "merlin99",
  "nuthatch",
  "pipit",
  "redstart",
  "sandpiper",
  "shrike",
  "turnstone",
  "whimbrel",
  "yellowhammer",
].map(person);
