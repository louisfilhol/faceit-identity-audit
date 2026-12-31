// SPDX-License-Identifier: AGPL-3.0-only
/** /api/friends: automatic checks and Discord alerts. */

import { requestJson } from "./client";
import type { CheckSchedule, FriendsConfig, FriendsStatus } from "./types";

export function fetchFriendsStatus(
  signal?: AbortSignal,
): Promise<FriendsStatus> {
  return requestJson("/api/friends/status", { signal });
}

export function saveSchedule(schedule: CheckSchedule): Promise<unknown> {
  return requestJson("/api/friends/scheduler", {
    method: "PUT",
    json: schedule,
  });
}

export function fetchFriendsConfig(
  signal?: AbortSignal,
): Promise<FriendsConfig> {
  return requestJson("/api/friends/config", { signal });
}

export function saveFriendsConfig(
  config: Omit<FriendsConfig, "_used_file">,
): Promise<unknown> {
  return requestJson("/api/friends/config", { method: "PUT", json: config });
}
