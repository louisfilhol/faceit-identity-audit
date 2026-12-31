// SPDX-License-Identifier: AGPL-3.0-only
import { useQuery } from "@tanstack/react-query";
import { fetchHealth } from "@/api/health";

const CHECK_EVERY_MS = 45_000;
/** While the app is down, look more often so the page comes back by itself. */
const RETRY_EVERY_MS = 4_000;

const NOT_INSTALLED =
  "The app isn’t fully installed. Run ./setup.sh in the project folder, then start it again.";

/** Whether the local server answers, and what it is able to do. */
export function useHealth() {
  const query = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => fetchHealth(signal),
    retry: false,
    refetchInterval: ({ state }) =>
      state.status === "error" ? RETRY_EVERY_MS : CHECK_EVERY_MS,
  });
  return {
    offline: query.isError,
    /** The server answered at least once since the page was opened. */
    hasAnswered: query.data !== undefined,
    /** Why demos can't be added, or null. */
    voiceProblem:
      query.data?.voice_problem ??
      (query.data?.voice_available === false ? NOT_INSTALLED : null),
  };
}
