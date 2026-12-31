// SPDX-License-Identifier: AGPL-3.0-only
import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Avatar } from "@/components/Avatar";
import type { FoundAccount } from "@/api/types";
import { demoBannedPlayer, isDemoMode } from "@/demo/demoMode";
import { formatDay, today } from "@/lib/format";
import { DateField } from "./DateField";
import { PlayerSearch } from "./PlayerSearch";

/** Step 1 of a case: who got banned, and when. */
export function BannedPlayerForm() {
  const navigate = useNavigate();
  const [player, setPlayer] = useState<FoundAccount | null>(null);
  // Filled in when coming back from the next step.
  const [params] = useSearchParams();
  const [since, setSince] = useState(params.get("since") ?? "");
  const [error, setError] = useState<string | null>(null);

  if (!player) {
    return (
      <>
        <PlayerSearch
          label="Their FACEIT nickname, or the link to their profile"
          button="Find player"
          initial={
            params.get("player") ?? (isDemoMode() ? demoBannedPlayer : "")
          }
          onFound={setPlayer}
        />
        {isDemoMode() ? (
          <p className="soft">
            This sample version only knows a few players. Use {demoBannedPlayer}
            .
          </p>
        ) : null}
      </>
    );
  }

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!since || since > today()) {
      setError(
        since ? "This date is in the future." : "Choose the day of the ban.",
      );
      return;
    }
    const query = new URLSearchParams({ player: player.nickname, since });
    void navigate(`/cases/new/friends?${query}`);
  };

  return (
    <form onSubmit={submit} noValidate>
      <div className="found-player">
        <Avatar account={player} size="large" />
        <div>
          <p className="case-name blue">{player.nickname}</p>
          {player.created_at ? (
            <p className="soft">
              On FACEIT since {formatDay(player.created_at)}
            </p>
          ) : null}
        </div>
        <button
          type="button"
          className="text-button"
          onClick={() => setPlayer(null)}
        >
          Not this player
        </button>
      </div>
      <DateField
        label="When were they banned?"
        hint="Not sure? Choose the last day you saw them play."
        value={since}
        error={error}
        onChange={(value) => {
          setSince(value);
          setError(null);
        }}
      />
      <div className="actions">
        <button type="submit" className="button primary">
          Choose which friends to watch
        </button>
      </div>
    </form>
  );
}
