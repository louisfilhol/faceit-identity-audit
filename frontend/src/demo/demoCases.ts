// SPDX-License-Identifier: AGPL-3.0-only
/** Ban cases of demo mode. They live as long as the page. */

import type { BanCase, NewCase, Suspect, SuspectLink } from "@/api/types";
import { banned, daysAgo, person, personBy, type Person } from "./story";

const account = ({ guid, nickname }: Person) => ({
  guid,
  nickname,
  avatar: null,
});

const link = (
  nickname: string,
  seenDaysAgo: number,
  was_there_at_first_check = false,
): SuspectLink => ({
  guid: person(nickname).guid,
  nickname,
  seen_at: daysAgo(seenDaysAgo),
  was_there_at_first_check,
});

function suspect(
  nickname: string,
  account_created_at: string | null,
  since: string,
  added_by: SuspectLink[],
): Suspect {
  return {
    ...account(person(nickname)),
    steamid: person(nickname).steamid,
    account_created_at,
    created_after_ban:
      account_created_at && account_created_at.slice(0, 10) >= since,
    added_by,
    added_by_count: added_by.length,
    dismissed: false,
  } as Suspect;
}

const watchedPerson = (p: Person, friend_count: number | null) => ({
  ...account(p),
  friend_count,
  last_checked: friend_count === null ? null : daysAgo(0),
  error: null,
});

const sinceKestrel = daysAgo(16).slice(0, 10);

const cases: BanCase[] = [
  {
    id: 1,
    banned: { ...account(banned), steamid: banned.steamid },
    since: sinceKestrel,
    last_checked: new Date(Date.now() - 12 * 60_000).toISOString(),
    watched: [
      watchedPerson(person("corvid"), 118),
      watchedPerson(person("dunlin"), 64),
      watchedPerson(person("lapwing"), 87),
      watchedPerson(person("tanager"), 203),
      watchedPerson(person("wren"), 41),
    ],
    suspects: [
      suspect("nightjar", daysAgo(14), sinceKestrel, [
        link("corvid", 11),
        link("tanager", 10),
        link("lapwing", 6),
      ]),
      suspect("mothwing", daysAgo(1190), sinceKestrel, [
        link("corvid", 8),
        link("dunlin", 5),
      ]),
      suspect("paperkite", null, sinceKestrel, [
        link("tanager", 13, true),
        link("wren", 13, true),
      ]),
    ],
  },
];

export function listCases() {
  return cases.map((item) => ({
    id: item.id,
    banned: item.banned,
    since: item.since,
    last_checked: item.last_checked,
    watched_count: item.watched.length,
    suspect_count: item.suspects.filter((s) => !s.dismissed).length,
  }));
}

export function findCase(id: number): BanCase | undefined {
  return cases.find((item) => item.id === id);
}

const watchedFrom = (guids: string[]) =>
  guids.flatMap((guid) => {
    const found = personBy("guid", guid);
    return found ? [watchedPerson(found, null)] : [];
  });

export function createCase(body: NewCase): BanCase | undefined {
  const player = personBy("guid", body.banned_guid);
  if (!player) return undefined;
  const created: BanCase = {
    id: Math.max(0, ...cases.map((item) => item.id)) + 1,
    banned: { ...account(player), steamid: player.steamid },
    since: body.since,
    last_checked: null,
    watched: watchedFrom(body.watched_guids),
    suspects: [],
  };
  cases.unshift(created);
  return created;
}

export function updateCase(
  item: BanCase,
  { since, watched_guids }: Partial<NewCase>,
): BanCase {
  if (since) item.since = since;
  if (watched_guids) {
    const known = new Map(item.watched.map((w) => [w.guid, w]));
    item.watched = watchedFrom(watched_guids).map(
      (person) => known.get(person.guid) ?? person,
    );
  }
  return item;
}

export function deleteCase(item: BanCase): void {
  cases.splice(cases.indexOf(item), 1);
}

/** The first check of a visitor's case finds an account that up to three of
 * the people they picked already have, whoever they picked. */
export function checkCase(item: BanCase): BanCase {
  const isFirst = item.last_checked === null;
  item.last_checked = new Date().toISOString();
  item.watched = item.watched.map((watched, i) => ({
    ...watched,
    friend_count: watched.friend_count ?? 58 + ((i * 37) % 90),
    last_checked: item.last_checked,
  }));
  if (isFirst) {
    const created = new Date(item.since);
    created.setUTCHours(18);
    item.suspects = [
      suspect(
        "fieldfare",
        created.toISOString(),
        item.since,
        item.watched.slice(0, 3).map((w) => link(w.nickname, 0, true)),
      ),
    ];
  }
  return item;
}
