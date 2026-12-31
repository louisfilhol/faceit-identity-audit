// SPDX-License-Identifier: AGPL-3.0-only
import { useState, type FormEvent } from "react";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { isNotFound } from "@/api/client";
import { useFindPlayer } from "@/features/cases/queries";
import { formatDay } from "@/lib/format";
import { useAllowPlayer, useRemovedPlayers, useRemovePlayer } from "./queries";

const STEAMID = /7656\d{13}/;

interface Target {
  steamid: string;
  /** Null when a Steam number was typed. */
  nickname: string | null;
}

export function VoiceRemoval() {
  const removed = useRemovedPlayers();
  return (
    <section>
      <h2>Remove a player from voice analysis</h2>
      <p>
        The app keeps the voice of everyone who talks in the demos you add. If a
        player doesn’t want that, remove them here. Their voice is deleted from
        this computer and ignored in every demo you add later.
      </p>
      <RemovalForm />
      <h3>Removed players</h3>
      {removed.isError ? (
        <LoadError
          title="The list could not be loaded"
          error={removed.error}
          onRetry={() => void removed.refetch()}
        />
      ) : removed.isPending ? (
        <Loading>Loading…</Loading>
      ) : removed.data.length === 0 ? (
        <p>Nobody has been removed.</p>
      ) : (
        <>
          <p>
            Only their SteamID and the date are kept, on purpose. The app needs
            the SteamID to go on ignoring them, but forgets everything else,
            even their nickname.
          </p>
          <ul className="removed">
            {removed.data.map((player) => (
              <RemovedRow key={player.steamid} {...player} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function RemovalForm() {
  const [text, setText] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const find = useFindPlayer();
  const remove = useRemovePlayer();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setDone(null);
    const query = text.trim();
    if (!query) {
      setProblem("Type who to remove first.");
      return;
    }
    const steamid = query.match(STEAMID)?.[0];
    if (steamid) {
      setTarget({ steamid, nickname: null });
      return;
    }
    find.mutate(query, {
      onSuccess: (player) =>
        player.steamid
          ? setTarget({ steamid: player.steamid, nickname: player.nickname })
          : setProblem(
              `FACEIT doesn’t say which Steam account ${player.nickname} uses. Type their SteamID instead: 17 digits, starting with 7656.`,
            ),
      onError: (error) =>
        setProblem(
          isNotFound(error)
            ? `No FACEIT player is called “${query}”. Capital letters matter.`
            : error.message,
        ),
    });
  };

  if (target) {
    const name = target.nickname ?? target.steamid;
    return (
      <div className="confirm">
        <p>
          Delete the voice of <strong>{name}</strong>? This can’t be undone. You
          would have to add their demos again.
        </p>
        <div className="actions">
          <button
            type="button"
            className="button danger"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(target.steamid, {
                onSuccess: () => {
                  setTarget(null);
                  setText("");
                  setDone(name);
                },
              })
            }
          >
            {remove.isPending ? "Deleting…" : `Remove ${name}`}
          </button>
          <button
            type="button"
            className="button"
            onClick={() => {
              setTarget(null);
              remove.reset();
            }}
          >
            Cancel
          </button>
        </div>
        {remove.isError ? (
          <p className="field-error" role="alert">
            Nothing was deleted. {remove.error.message}
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <form className="field" onSubmit={submit} noValidate>
      <label htmlFor="remove-player">
        FACEIT nickname, profile link or SteamID
      </label>
      <div className="field-row">
        <input
          id="remove-player"
          type="text"
          value={text}
          autoCapitalize="none"
          autoCorrect="off"
          autoComplete="off"
          spellCheck={false}
          aria-invalid={problem !== null}
          aria-describedby={problem ? "remove-player-error" : undefined}
          onChange={(event) => {
            setText(event.target.value);
            setProblem(null);
          }}
        />
        <button type="submit" className="button" disabled={find.isPending}>
          {find.isPending ? "Searching…" : "Find player"}
        </button>
      </div>
      {problem ? (
        <p className="field-error" id="remove-player-error" role="alert">
          {problem}
        </p>
      ) : null}
      {done ? <p role="status">{done} was removed.</p> : null}
    </form>
  );
}

function RemovedRow({
  steamid,
  opted_out_at,
}: {
  steamid: string;
  opted_out_at: string;
}) {
  const allow = useAllowPlayer();
  return (
    <li>
      <span>
        <span className="file-name">{steamid}</span>
        <span className="soft">Removed on {formatDay(opted_out_at)}</span>
      </span>
      <button
        type="button"
        className="button"
        aria-label={`Allow again ${steamid}`}
        disabled={allow.isPending}
        onClick={() => allow.mutate(steamid)}
      >
        Allow again
      </button>
      {allow.isError ? (
        <p className="field-error" role="alert">
          {allow.error.message}
        </p>
      ) : null}
    </li>
  );
}
