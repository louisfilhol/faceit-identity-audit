// SPDX-License-Identifier: AGPL-3.0-only
/** /api/friends: looking players up and following ban cases. */

import { requestJson, withQuery } from "./client";
import type {
  Account,
  BanCase,
  CaseSummary,
  FoundAccount,
  NewCase,
} from "./types";

const UNNAMED = "Unnamed player";

/** FACEIT sometimes leaves a nickname out. */
function named<T extends { nickname: string }>(item: T): T {
  return { ...item, nickname: item.nickname ?? UNNAMED };
}

async function readCase(request: Promise<BanCase>): Promise<BanCase> {
  const banCase = await request;
  return {
    ...banCase,
    banned: named(banCase.banned),
    watched: banCase.watched.map(named),
    suspects: banCase.suspects.map((suspect) => ({
      ...named(suspect),
      added_by: suspect.added_by.map(named),
    })),
  };
}

/** `q` is a nickname (capital letters matter) or a profile link. */
export function lookupPlayer(
  q: string,
  signal?: AbortSignal,
): Promise<FoundAccount> {
  return requestJson(withQuery("/api/friends/lookup", { q }), { signal });
}

/** Friends without a nickname are left out: nobody could recognise them. */
export async function fetchFriendsOf(
  guid: string,
  signal?: AbortSignal,
): Promise<Account[]> {
  const { friends } = await requestJson<{ friends: Account[] }>(
    `/api/friends/lookup/${encodeURIComponent(guid)}/friends`,
    { signal },
  );
  return friends.filter((friend) => Boolean(friend.nickname));
}

export async function fetchCases(signal?: AbortSignal): Promise<CaseSummary[]> {
  const cases = await requestJson<CaseSummary[]>("/api/friends/cases", {
    signal,
  });
  return cases.map((item) => ({ ...item, banned: named(item.banned) }));
}

export function fetchCase(id: number, signal?: AbortSignal): Promise<BanCase> {
  return readCase(requestJson(`/api/friends/cases/${id}`, { signal }));
}

export function createCase(body: NewCase): Promise<BanCase> {
  return readCase(
    requestJson("/api/friends/cases", { method: "POST", json: body }),
  );
}

export function updateCase(
  id: number,
  changes: Partial<Pick<NewCase, "since" | "watched_guids">>,
): Promise<BanCase> {
  return readCase(
    requestJson(`/api/friends/cases/${id}`, {
      method: "PATCH",
      json: changes,
    }),
  );
}

export function deleteCase(id: number): Promise<unknown> {
  return requestJson(`/api/friends/cases/${id}`, { method: "DELETE" });
}

/** Reads every watched friend list now, which can take a minute. */
export function checkCase(id: number): Promise<BanCase> {
  return readCase(
    requestJson(`/api/friends/cases/${id}/check`, { method: "POST" }),
  );
}

export function dismissSuspect(
  id: number,
  guid: string,
  dismissed: boolean,
): Promise<BanCase> {
  return readCase(
    requestJson(
      `/api/friends/cases/${id}/suspects/${encodeURIComponent(guid)}`,
      { method: "PUT", json: { dismissed } },
    ),
  );
}
