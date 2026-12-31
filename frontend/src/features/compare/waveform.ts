// SPDX-License-Identifier: AGPL-3.0-only
import { useQuery } from "@tanstack/react-query";
import { fetchClip } from "@/api/voice";

const BARS = 56;

/** Loudness of each slice of a recording, 0 to 1, loudest slice at 1. */
export function toBars(samples: Float32Array, count = BARS): number[] {
  const size = Math.max(1, Math.floor(samples.length / count));
  const levels = Array.from({ length: count }, (_, i) => {
    const slice = samples.subarray(i * size, (i + 1) * size);
    const energy = slice.reduce((sum, value) => sum + value * value, 0);
    return Math.sqrt(energy / size);
  });
  const loudest = Math.max(...levels) || 1;
  return levels.map((level) => level / loudest);
}

async function loadBars(url: string, signal: AbortSignal): Promise<number[]> {
  const bytes = await fetchClip(url, signal);
  // An offline context decodes without asking for a sound device.
  const audio = await new OfflineAudioContext(1, 1, 16_000).decodeAudioData(
    bytes,
  );
  return toBars(audio.getChannelData(0));
}

/** The shape of a clip. Decorative: a clip plays without it. */
export function useWaveform(url: string | null): number[] | undefined {
  const { data } = useQuery({
    queryKey: ["waveform", url],
    queryFn: ({ signal }) => loadBars(url as string, signal),
    enabled: url !== null && typeof OfflineAudioContext !== "undefined",
    staleTime: Infinity,
    retry: false,
  });
  return data;
}
