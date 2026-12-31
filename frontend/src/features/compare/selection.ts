// SPDX-License-Identifier: AGPL-3.0-only
/** What is being compared lives in the address, so that every step can be
 * reloaded, shared, and left with the back button. */

import type { Demo, VoiceRef } from "@/api/types";

export type Side = 1 | 2;

export interface Selection {
  demo1?: number;
  player1?: string;
  demo2?: number;
  player2?: string;
  /** Side whose list is sorted by likeness with the other side's player. */
  closest?: Side;
  /** Ban case the comparison was opened from. */
  fromCase?: number;
}

function readNumber(value: string | null): number | undefined {
  return value && /^\d+$/.test(value) ? Number(value) : undefined;
}

export function readSelection(params: URLSearchParams): Selection {
  const closest = readNumber(params.get("closest"));
  return {
    demo1: readNumber(params.get("demo1")),
    player1: params.get("player1") ?? undefined,
    demo2: readNumber(params.get("demo2")),
    player2: params.get("player2") ?? undefined,
    closest: closest === 1 || closest === 2 ? closest : undefined,
    fromCase: readNumber(params.get("case")),
  };
}

function withSelection(path: string, selection: Selection): string {
  const { fromCase, ...rest } = selection;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...rest, case: fromCase })) {
    if (value !== undefined) params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}

export const demosPath = (selection: Selection) =>
  withSelection("/", selection);
export const playersPath = (selection: Selection) =>
  withSelection("/players", selection);
export const resultPath = (selection: Selection) =>
  withSelection("/result", selection);

export function voiceOn(selection: Selection, side: Side): VoiceRef | null {
  const demo_id = side === 1 ? selection.demo1 : selection.demo2;
  const steamid = side === 1 ? selection.player1 : selection.player2;
  return demo_id !== undefined && steamid ? { demo_id, steamid } : null;
}

/** Puts a demo on one side. The player there was picked in the old demo. */
export function withDemo(
  selection: Selection,
  side: Side,
  demoId: Demo["demo_id"] | undefined,
): Selection {
  return side === 1
    ? { ...selection, demo1: demoId, player1: undefined, closest: undefined }
    : { ...selection, demo2: demoId, player2: undefined, closest: undefined };
}

export function withPlayer(
  selection: Selection,
  side: Side,
  steamid: string,
): Selection {
  return side === 1
    ? { ...selection, player1: steamid }
    : { ...selection, player2: steamid };
}
