// SPDX-License-Identifier: AGPL-3.0-only
import type { SuspectLink } from "@/api/types";
import { banCase, suspect } from "@/test/harness";
import { accountsToCheck, whySuspect } from "./suspectText";

const link = (nickname: string, atFirstCheck = false): SuspectLink => ({
  guid: nickname,
  nickname,
  seen_at: "2026-12-05T10:00:00Z",
  was_there_at_first_check: atFirstCheck,
});

const why = (added_by: SuspectLink[], created: string | null, watched = 5) =>
  whySuspect(
    suspect({
      added_by,
      added_by_count: added_by.length,
      account_created_at: created,
      created_after_ban: created && created >= "2026-12-01" ? true : null,
    }),
    banCase({
      watched: Array.from({ length: watched }, (_, i) => ({
        ...banCase().watched[0]!,
        guid: `w${i}`,
      })),
    }),
  );

it("counts the accounts of a case without calling them new", () => {
  expect([0, 1, 3].map(accountsToCheck)).toEqual([
    "No account to check yet",
    "1 account to check",
    "3 accounts to check",
  ]);
});

describe("why an account is a suspect", () => {
  it.each([
    [
      "seen being added",
      why([link("a"), link("b")], "2024-10-01T00:00:00Z"),
      "Added since the ban by 2 of the 5 people you watch (a and b). Account created 2 years before the ban.",
    ],
    [
      "new, but already there at the first check",
      why([link("a", true)], "2026-12-01T09:00:00Z"),
      "Already a friend of 1 of the 5 people you watch (a) when you started. Account created the day of the ban.",
    ],
    [
      "shared by several, with nothing else known",
      why([link("a", true), link("b", true)], null),
      "Already a friend of 2 of the 5 people you watch (a and b) when you started. It wasn’t in banned_guy’s own friend list.",
    ],
    [
      "both added and already there",
      why([link("a"), link("b", true)], null),
      "Added since the ban by 1 of the 5 people you watch (a), and already a friend of b when you started.",
    ],
    [
      "added by everyone",
      why(
        ["a", "b", "c", "d", "e"].map((n) => link(n)),
        null,
      ),
      "Added since the ban by all 5 people you watch (a, b, c and 2 more).",
    ],
    [
      "both of two people",
      why([link("a"), link("b")], null, 2),
      "Added since the ban by both people you watch (a and b).",
    ],
    [
      "only one person watched",
      why([link("a")], null, 1),
      "Added since the ban by a.",
    ],
  ])("%s", (_case, text, expected) => {
    expect(text).toBe(expected);
  });
});
