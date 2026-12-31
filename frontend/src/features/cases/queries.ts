// SPDX-License-Identifier: AGPL-3.0-only
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  checkCase,
  createCase,
  deleteCase,
  dismissSuspect,
  fetchCase,
  fetchCases,
  fetchFriendsOf,
  lookupPlayer,
  updateCase,
} from "@/api/cases";
import type { BanCase, NewCase } from "@/api/types";

const casesKey = ["cases"];
const caseKey = (id: number) => ["case", id];

export function useCases() {
  return useQuery({
    queryKey: casesKey,
    queryFn: ({ signal }) => fetchCases(signal),
  });
}

/** Automatic checks update a case while its page is open. */
const REFRESH_EVERY_MS = 60_000;

export function useCase(id: number) {
  return useQuery({
    queryKey: caseKey(id),
    queryFn: ({ signal }) => fetchCase(id, signal),
    refetchInterval: REFRESH_EVERY_MS,
    retry: false,
  });
}

/** Every change to a case answers with the whole case: show it right away. */
function useCaseSaved() {
  const queryClient = useQueryClient();
  return (banCase: BanCase) => {
    queryClient.setQueryData(caseKey(banCase.id), banCase);
    void queryClient.invalidateQueries({ queryKey: casesKey });
  };
}

export function useCreateCase() {
  return useMutation({
    mutationFn: (body: NewCase) => createCase(body),
    onSuccess: useCaseSaved(),
  });
}

export function useUpdateCase(id: number) {
  return useMutation({
    mutationFn: (changes: Parameters<typeof updateCase>[1]) =>
      updateCase(id, changes),
    onSuccess: useCaseSaved(),
  });
}

export function useCheckCase(id: number) {
  return useMutation({
    mutationFn: () => checkCase(id),
    onSuccess: useCaseSaved(),
  });
}

export function useDismissSuspect(id: number) {
  return useMutation({
    mutationFn: (suspect: { guid: string; dismissed: boolean }) =>
      dismissSuspect(id, suspect.guid, suspect.dismissed),
    onSuccess: useCaseSaved(),
  });
}

export function useDeleteCase(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => deleteCase(id),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: caseKey(id) });
      return queryClient.invalidateQueries({ queryKey: casesKey });
    },
  });
}

export function usePlayer(q: string | null) {
  return useQuery({
    queryKey: ["player", q],
    queryFn: ({ signal }) => lookupPlayer(q as string, signal),
    enabled: Boolean(q),
    retry: false,
    staleTime: 5 * 60_000,
  });
}

export function useFindPlayer() {
  return useMutation({ mutationFn: (q: string) => lookupPlayer(q) });
}

export function useFriendsOf(guid: string | undefined) {
  return useQuery({
    queryKey: ["friends-of", guid],
    queryFn: ({ signal }) => fetchFriendsOf(guid as string, signal),
    enabled: guid !== undefined,
    retry: false,
    staleTime: 60_000,
  });
}
