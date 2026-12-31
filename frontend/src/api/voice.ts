// SPDX-License-Identifier: AGPL-3.0-only
/** /api/voice: demos, comparisons and players removed from voice analysis. */

import { demoClipUrl } from "@/demo/clips";
import { isDemoMode } from "@/demo/demoMode";
import { requestBytes, requestJson } from "./client";
import type {
  CloseVoice,
  Comparison,
  Demo,
  DemoSpeakers,
  IngestAccepted,
  IngestJob,
  RemovedPlayer,
  VoiceRef,
} from "./types";

export function fetchDemos(signal?: AbortSignal): Promise<Demo[]> {
  return requestJson("/api/voice/demos", { signal });
}

export function fetchSpeakers(
  demoId: number,
  signal?: AbortSignal,
): Promise<DemoSpeakers> {
  return requestJson(`/api/voice/demos/${demoId}/speakers`, { signal });
}

/** The analysis runs in the background: poll `fetchIngestJob` for its end. */
export function uploadDemo(file: File): Promise<IngestAccepted> {
  const form = new FormData();
  form.append("file", file);
  return requestJson("/api/voice/ingest", { method: "POST", body: form });
}

export function fetchIngestJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<IngestJob> {
  return requestJson(`/api/voice/ingest/${encodeURIComponent(jobId)}`, {
    signal,
  });
}

export function compareVoices(
  a: VoiceRef,
  b: VoiceRef,
  signal?: AbortSignal,
): Promise<Comparison> {
  return requestJson("/api/voice/compare", {
    method: "POST",
    json: { a, b },
    signal,
  });
}

export function fetchClosest(
  voice: VoiceRef,
  otherDemoId: number,
  signal?: AbortSignal,
): Promise<{ results: CloseVoice[] }> {
  return requestJson("/api/voice/closest", {
    method: "POST",
    json: { ...voice, other_demo_id: otherDemoId },
    signal,
  });
}

/** Address of a player's clip, or null when there is none to play. */
export function clipUrl(voice: VoiceRef): string | null {
  if (isDemoMode()) return demoClipUrl(voice);
  return `/api/voice/clips/${voice.demo_id}/${encodeURIComponent(voice.steamid)}`;
}

export function fetchClip(
  url: string,
  signal?: AbortSignal,
): Promise<ArrayBuffer> {
  return requestBytes(url, signal);
}

export function fetchRemovedPlayers(
  signal?: AbortSignal,
): Promise<RemovedPlayer[]> {
  return requestJson("/api/voice/opt-outs", { signal });
}

export function removePlayer(steamid: string): Promise<unknown> {
  return requestJson(`/api/voice/opt-outs/${encodeURIComponent(steamid)}`, {
    method: "PUT",
  });
}

export function allowPlayer(steamid: string): Promise<unknown> {
  return requestJson(`/api/voice/opt-outs/${encodeURIComponent(steamid)}`, {
    method: "DELETE",
  });
}
