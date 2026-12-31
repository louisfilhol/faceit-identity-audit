// SPDX-License-Identifier: AGPL-3.0-only
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchFriendsConfig,
  fetchFriendsStatus,
  saveFriendsConfig,
  saveSchedule,
} from "@/api/settings";
import { allowPlayer, fetchRemovedPlayers, removePlayer } from "@/api/voice";
import type { FriendsConfig } from "@/api/types";
import { useVoiceDataChanged } from "@/features/compare/queries";

const statusKey = ["friends-status"];
const configKey = ["friends-config"];
const removedKey = ["removed-players"];

export function useFriendsStatus() {
  return useQuery({
    queryKey: statusKey,
    queryFn: ({ signal }) => fetchFriendsStatus(signal),
  });
}

export function useSaveSchedule() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: saveSchedule,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: statusKey }),
  });
}

export function useFriendsConfig() {
  return useQuery({
    queryKey: configKey,
    queryFn: ({ signal }) => fetchFriendsConfig(signal),
  });
}

/** Saves the Discord fields and leaves the rest of the file as it is. */
export function useSaveDiscord(config: FriendsConfig) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      discord: Pick<FriendsConfig, "discord_webhook" | "discord_ping">,
    ) => {
      const { _used_file, ...saved } = config;
      return saveFriendsConfig({
        ...saved,
        // The example file lists an account that isn't the user's.
        accounts: _used_file === "config.json" ? saved.accounts : [],
        ...discord,
      });
    },
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: configKey }),
        queryClient.invalidateQueries({ queryKey: statusKey }),
      ]),
  });
}

export function useRemovedPlayers() {
  return useQuery({
    queryKey: removedKey,
    queryFn: ({ signal }) => fetchRemovedPlayers(signal),
  });
}

export function useRemovePlayer() {
  const queryClient = useQueryClient();
  const voiceDataChanged = useVoiceDataChanged();
  return useMutation({
    mutationFn: removePlayer,
    onSuccess: () => {
      void voiceDataChanged();
      return queryClient.invalidateQueries({ queryKey: removedKey });
    },
  });
}

export function useAllowPlayer() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: allowPlayer,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: removedKey }),
  });
}
