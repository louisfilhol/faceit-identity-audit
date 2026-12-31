// SPDX-License-Identifier: AGPL-3.0-only
import {
  keepPreviousData,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import {
  compareVoices,
  fetchClosest,
  fetchDemos,
  fetchSpeakers,
} from "@/api/voice";
import { isNotFound } from "@/api/client";
import type { Demo, Speaker, VoiceRef } from "@/api/types";

/** Everything below depends on the stored demos. */
const VOICE = "voice";

/** To call when a demo was added or a player removed from voice analysis. */
export function useVoiceDataChanged() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: [VOICE] });
}

const demosQuery = {
  queryKey: [VOICE, "demos"],
  queryFn: ({ signal }: { signal: AbortSignal }) => fetchDemos(signal),
};

const speakersQuery = (demoId: number) => ({
  queryKey: [VOICE, "speakers", demoId],
  queryFn: ({ signal }: { signal: AbortSignal }) =>
    fetchSpeakers(demoId, signal),
});

export function useDemos() {
  return useQuery(demosQuery);
}

export function useSpeakers(demoId: number | undefined) {
  return useQuery({
    ...speakersQuery(demoId ?? 0),
    enabled: demoId !== undefined,
  });
}

export function useComparison(a: VoiceRef | null, b: VoiceRef | null) {
  return useQuery({
    queryKey: [VOICE, "compare", a, b],
    queryFn: ({ signal }) =>
      compareVoices(a as VoiceRef, b as VoiceRef, signal),
    enabled: a !== null && b !== null,
    retry: false,
  });
}

/** Players of one demo, most like `voice` first. */
export function useClosest(voice: VoiceRef | null, otherDemoId?: number) {
  return useQuery({
    queryKey: [VOICE, "closest", voice, otherDemoId],
    queryFn: ({ signal }) =>
      fetchClosest(voice as VoiceRef, otherDemoId as number, signal),
    enabled: voice !== null && otherDemoId !== undefined,
    retry: false,
    placeholderData: keepPreviousData,
  });
}

export interface Recording {
  demo: Demo;
  speaker: Speaker;
}

/** The demo in which a player can be heard best, or null. */
async function findRecording(
  queryClient: QueryClient,
  steamid: string,
): Promise<Recording | null> {
  const demos = await queryClient.fetchQuery(demosQuery);
  const found = await Promise.all(
    demos.map(async (demo) => {
      const { speakers } = await queryClient
        .fetchQuery(speakersQuery(demo.demo_id))
        .catch((error: unknown) => {
          // Deleted since the list was read.
          if (isNotFound(error)) return { speakers: [] };
          throw error;
        });
      const speaker = speakers.find((s) => s.steamid === steamid);
      return speaker ? [{ demo, speaker }] : [];
    }),
  );
  const [best] = found
    .flat()
    .sort(
      (x, y) =>
        Number(y.speaker.usable) - Number(x.speaker.usable) ||
        y.speaker.speech_sec - x.speaker.speech_sec,
    );
  return best ?? null;
}

export function useRecordingOf(steamid: string | null | undefined) {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: [VOICE, "recording", steamid],
    queryFn: () => findRecording(queryClient, steamid as string),
    enabled: Boolean(steamid),
  });
}
