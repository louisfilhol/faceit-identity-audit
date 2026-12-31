// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import { Loading } from "@/components/Loading";
import { Notice } from "@/components/Notice";
import type { Account } from "@/api/types";
import { formatNames, plural } from "@/lib/format";
import { PlayerSearch } from "./PlayerSearch";
import { useFriendsOf } from "./queries";

const MAX_WATCHED = 30;
/** From here on, the limit is worth mentioning. */
const NEARLY_FULL = 25;
/** Friend lists can hold hundreds of names: the filter is the way in. */
const SHOWN_AT_FIRST = 60;

/** Picks 1 to 30 people among the banned player's friends, or by nickname. */
export function FriendPicker({
  banned,
  initial = [],
  submitLabel,
  saving,
  error,
  onSubmit,
}: {
  banned: Account;
  initial?: Account[];
  submitLabel: string;
  saving: boolean;
  error: Error | null;
  onSubmit: (watched: Account[]) => void;
}) {
  const friends = useFriendsOf(banned.guid);
  const [watched, setWatched] = useState<Account[]>(initial);
  /** People added by nickname, listed first. */
  const [added, setAdded] = useState<Account[]>([]);
  const [filter, setFilter] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const isWatched = (guid: string) => watched.some((w) => w.guid === guid);
  const listed = friends.data ?? [];
  const everyone = uniqueByGuid([...added, ...initial, ...listed]).sort(
    (a, b) =>
      a.nickname.localeCompare(b.nickname, "en", { sensitivity: "base" }),
  );
  const wanted = filter.trim().toLowerCase();
  const matching = everyone.filter((friend) =>
    friend.nickname.toLowerCase().includes(wanted),
  );
  const shown = showAll ? matching : matching.slice(0, SHOWN_AT_FIRST);
  const isFull = watched.length >= MAX_WATCHED;

  const toggle = (account: Account) => {
    setProblem(null);
    setWatched((current) =>
      current.some((w) => w.guid === account.guid)
        ? current.filter((w) => w.guid !== account.guid)
        : [...current, account],
    );
  };

  const addByNickname = (account: Account) => {
    setFilter("");
    if (account.guid === banned.guid) {
      setProblem("That’s the banned player. Add one of their friends.");
      return;
    }
    if (isWatched(account.guid)) {
      setProblem(`You already watch ${account.nickname}.`);
      return;
    }
    if (isFull) {
      setProblem(`You can watch up to ${MAX_WATCHED} people in one case.`);
      return;
    }
    setAdded((current) => [account, ...current]);
    toggle(account);
  };

  const search = (
    <PlayerSearch
      label={
        listed.length > 0
          ? "Someone missing? Add them by nickname or profile link"
          : "Add someone by nickname or profile link"
      }
      button="Add"
      onFound={addByNickname}
    />
  );

  return (
    <div className="picker">
      <p className="lead">
        The people <b className="blue">{banned.nickname}</b> played with most
        are the best choice: they are the most likely to add a new account. Not
        sure? Any ten will do, and you can change them later. Only public friend
        lists are read.
      </p>
      {friends.isPending ? (
        <Loading>Loading {banned.nickname}’s friends…</Loading>
      ) : null}
      {friends.isError ? (
        <Notice
          tone="problem"
          title={`${banned.nickname}’s friend list can’t be read`}
          action={
            <button
              type="button"
              className="button"
              onClick={() => void friends.refetch()}
            >
              Try again
            </button>
          }
        >
          <p>{friends.error.message}</p>
          <p>
            You don’t need the list: add the people they played with by nickname
            below. A match page on FACEIT shows who was on their team.
          </p>
        </Notice>
      ) : null}
      {friends.data?.length === 0 ? (
        <Notice title={`${banned.nickname} has no friends on FACEIT`}>
          <p>
            Add the people they played with by nickname below. A match page on
            FACEIT shows who was on their team.
          </p>
        </Notice>
      ) : null}

      {friends.isPending || listed.length > 0 ? null : search}

      {everyone.length > 0 ? (
        <fieldset>
          <legend className="visually-hidden">People you can watch</legend>
          {everyone.length > 12 ? (
            <div className="field">
              <label htmlFor="friend-filter">
                Find someone among {plural(everyone.length, "friend")}
              </label>
              <input
                id="friend-filter"
                type="search"
                autoComplete="off"
                spellCheck={false}
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              />
            </div>
          ) : null}
          {matching.length === 0 ? (
            <p>
              No friend is called “{filter.trim()}”. You can add anyone by
              nickname below.
            </p>
          ) : null}
          <div className="friends">
            {shown.map((friend) => (
              <label key={friend.guid} className="friend">
                <input
                  type="checkbox"
                  checked={isWatched(friend.guid)}
                  disabled={isFull && !isWatched(friend.guid)}
                  onChange={() => toggle(friend)}
                />
                <span className="friend-name">{friend.nickname}</span>
              </label>
            ))}
          </div>
          {shown.length < matching.length ? (
            <button
              type="button"
              className="text-button"
              onClick={() => setShowAll(true)}
            >
              Show all {matching.length}
            </button>
          ) : null}
        </fieldset>
      ) : null}

      {listed.length > 0 ? search : null}

      <div className={watched.length > 0 ? "step-end ready" : "step-end"}>
        <p className="picked" role="status">
          {watched.length === 0 ? (
            "Nobody picked yet."
          ) : (
            <>
              <strong>
                {isFull
                  ? `${MAX_WATCHED} people, the most for one case:`
                  : watched.length >= NEARLY_FULL
                    ? `${watched.length} of ${MAX_WATCHED} people at most:`
                    : `${plural(watched.length, "person", "people")}:`}
              </strong>{" "}
              {formatNames(watched.map((account) => account.nickname))}
            </>
          )}
        </p>
        {problem || error ? (
          <p className="field-error" role="alert">
            {problem ?? error?.message}
          </p>
        ) : null}
        <button
          type="button"
          className="button primary"
          disabled={saving}
          onClick={() =>
            watched.length === 0
              ? setProblem("Pick at least one person to watch.")
              : onSubmit(watched)
          }
        >
          {saving ? "Saving…" : submitLabel}
        </button>
      </div>
    </div>
  );
}

function uniqueByGuid(accounts: Account[]): Account[] {
  return [...new Map(accounts.map((a) => [a.guid, a])).values()];
}
