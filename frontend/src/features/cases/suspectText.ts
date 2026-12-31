// SPDX-License-Identifier: AGPL-3.0-only
/** Why an account is a suspect, from known facts only. */

import type { BanCase, Suspect, SuspectLink } from "@/api/types";
import { daysBetween, formatNames, formatSpan, plural } from "@/lib/format";

/** Not "new accounts": some may be older than the ban. */
export function accountsToCheck(count: number): string {
  return count === 0
    ? "No account to check yet"
    : `${plural(count, "account")} to check`;
}

function names(links: SuspectLink[]): string {
  return formatNames(links.map((link) => link.nickname));
}

/** An account that was already in a list at the first check may have been there
 * for years, so only friendships seen appearing are called "added". */
function friendsSentence({ added_by }: Suspect, watchedCount: number): string {
  const before = added_by.filter((link) => link.was_there_at_first_check);
  const added = added_by.filter((link) => !link.was_there_at_first_check);
  const people = (links: SuspectLink[]) => {
    if (watchedCount === 1) return names(links);
    const count =
      links.length === watchedCount
        ? watchedCount === 2
          ? "both people"
          : `all ${watchedCount} people`
        : `${links.length} of the ${watchedCount} people`;
    return `${count} you watch (${names(links)})`;
  };
  if (before.length === 0) return `Added since the ban by ${people(added)}.`;
  if (added.length === 0) {
    return `Already a friend of ${people(before)} when you started.`;
  }
  return `Added since the ban by ${people(added)}, and already a friend of ${names(before)} when you started.`;
}

function ageSentence(suspect: Suspect, since: string): string | null {
  if (!suspect.account_created_at) return null;
  const days = daysBetween(since, suspect.account_created_at);
  if (days === 0) return "Account created the day of the ban.";
  return days > 0
    ? `Account created ${formatSpan(days)} after the ban.`
    : `Account created ${formatSpan(-days)} before the ban.`;
}

/** The server only lists an account that nothing shows to be new when it was
 * missing from the banned player's own friends. */
function strangerSentence(suspect: Suspect, bannedName: string): string | null {
  const seenAdded = suspect.added_by.some((l) => !l.was_there_at_first_check);
  return seenAdded || suspect.created_after_ban
    ? null
    : `It wasn’t in ${bannedName}’s own friend list.`;
}

export function whySuspect(suspect: Suspect, banCase: BanCase): string {
  const { watched, since, banned } = banCase;
  return [
    friendsSentence(suspect, watched.length),
    ageSentence(suspect, since),
    strangerSentence(suspect, banned.nickname),
  ]
    .filter(Boolean)
    .join(" ");
}
