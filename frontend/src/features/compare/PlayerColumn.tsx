// SPDX-License-Identifier: AGPL-3.0-only
import type { UseQueryResult } from "@tanstack/react-query";
import type { CloseVoice, DemoSpeakers, Speaker, Verdict } from "@/api/types";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { formatTalkTime } from "@/lib/format";
import { nameOf } from "./playerName";
import { useClosest } from "./queries";
import { voiceOn, type Selection, type Side } from "./selection";

const LIKENESS: Record<Verdict, string> = {
  same: "Very similar",
  unclear: "Can’t tell",
  different: "Different",
};

/** The players of one demo, one of whom can be picked. */
export function PlayerColumn({
  side,
  speakers,
  otherSpeakers,
  selection,
  onPick,
  onSortByVoice,
}: {
  side: Side;
  speakers: UseQueryResult<DemoSpeakers>;
  otherSpeakers: UseQueryResult<DemoSpeakers>;
  selection: Selection;
  onPick: (steamid: string) => void;
  onSortByVoice: (on: boolean) => void;
}) {
  const picked = voiceOn(selection, side);
  const other = voiceOn(selection, side === 1 ? 2 : 1);
  const demoId = side === 1 ? selection.demo1 : selection.demo2;
  const sorted = selection.closest === side && other !== null;
  const closest = useClosest(sorted ? other : null, demoId);
  const otherPlayer = otherSpeakers.data?.speakers.find(
    (s) => s.steamid === other?.steamid,
  );

  const rows = sortRows(
    speakers.data?.speakers ?? [],
    sorted ? closest.data?.results : undefined,
  );

  return (
    <fieldset className={`players ${side === 1 ? "blue" : "gold"}`}>
      <legend>
        Demo {side}
        {speakers.data ? (
          <span className="file-name">{speakers.data.name}</span>
        ) : null}
      </legend>
      {speakers.isError ? (
        <LoadError
          title="The players of this demo could not be loaded"
          error={speakers.error}
          onRetry={() => void speakers.refetch()}
        />
      ) : speakers.isPending ? (
        <Loading>Loading the players…</Loading>
      ) : rows.length === 0 ? (
        <p className="players-empty">
          Nobody talks in this demo. Some matches are recorded without voice
          chat. Choose another demo.
        </p>
      ) : (
        <>
          {sorted && closest.isPending ? (
            <Loading>Listening to everyone…</Loading>
          ) : null}
          {sorted && closest.isError ? (
            <p className="field-error" role="alert">
              The voices could not be sorted. {closest.error.message}
            </p>
          ) : null}
          {rows.map(({ speaker, close }) => (
            <label
              key={speaker.steamid}
              className={speaker.usable ? "player" : "player off"}
            >
              <input
                type="radio"
                name={`player-${side}`}
                value={speaker.steamid}
                checked={picked?.steamid === speaker.steamid}
                disabled={!speaker.usable}
                onChange={() => onPick(speaker.steamid)}
              />
              <span className="player-name">{nameOf(speaker)}</span>
              <span
                className={
                  close?.verdict === "same"
                    ? "player-fact alike"
                    : "player-fact"
                }
              >
                {!speaker.usable
                  ? `Talks too little (${formatTalkTime(speaker.speech_sec)})`
                  : close
                    ? LIKENESS[close.verdict]
                    : formatTalkTime(speaker.speech_sec)}
              </span>
            </label>
          ))}
          {otherPlayer ? (
            <button
              type="button"
              className="text-button sort-by-voice"
              onClick={() => onSortByVoice(!sorted)}
            >
              {sorted
                ? "Sort by talk time again"
                : `Not sure who? Show the voices closest to ${nameOf(otherPlayer)}`}
            </button>
          ) : null}
        </>
      )}
    </fieldset>
  );
}

/** Closest voices first when known, players who can't be compared last. */
function sortRows(speakers: Speaker[], closest: CloseVoice[] | undefined) {
  const rank = new Map(closest?.map((c, i) => [c.steamid, i]));
  return speakers
    .map((speaker) => ({
      speaker,
      close: closest?.find((c) => c.steamid === speaker.steamid),
    }))
    .sort(
      (x, y) =>
        Number(y.speaker.usable) - Number(x.speaker.usable) ||
        (rank.get(x.speaker.steamid) ?? speakers.length) -
          (rank.get(y.speaker.steamid) ?? speakers.length),
    );
}
