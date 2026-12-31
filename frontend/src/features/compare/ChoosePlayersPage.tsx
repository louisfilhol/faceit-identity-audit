// SPDX-License-Identifier: AGPL-3.0-only
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { PageHeading } from "@/components/PageHeading";
import { isDemoMode } from "@/demo/demoMode";
import { playersWithClip } from "@/demo/voices";
import { formatList } from "@/lib/format";
import { PlayerColumn } from "./PlayerColumn";
import { useSpeakers } from "./queries";
import {
  demosPath,
  playersPath,
  readSelection,
  resultPath,
  voiceOn,
  withPlayer,
  type Selection,
} from "./selection";

/** Step 2: which player in each demo. */
export function ChoosePlayersPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const selection = readSelection(params);
  const speakers1 = useSpeakers(selection.demo1);
  const speakers2 = useSpeakers(selection.demo2);

  if (selection.demo1 === undefined || selection.demo2 === undefined) {
    return <Navigate to={demosPath(selection)} replace />;
  }

  const update = (next: Selection) =>
    void navigate(playersPath(next), { replace: true });
  const voice1 = voiceOn(selection, 1);
  const voice2 = voiceOn(selection, 2);
  const isSameVoice =
    voice1 !== null &&
    voice1.demo_id === voice2?.demo_id &&
    voice1.steamid === voice2.steamid;

  return (
    <>
      <Link className="back" to={demosPath(selection)}>
        Change the demos
      </Link>
      <PageHeading title="Choose the players">
        Who do you want to compare?
      </PageHeading>
      <p className="lead">
        These players talk in each demo, with how long they talk.
      </p>
      <div className="two">
        <PlayerColumn
          side={1}
          speakers={speakers1}
          otherSpeakers={speakers2}
          selection={selection}
          onPick={(id) => update(withPlayer(selection, 1, id))}
          onSortByVoice={(on) =>
            update({ ...selection, closest: on ? 1 : undefined })
          }
        />
        <PlayerColumn
          side={2}
          speakers={speakers2}
          otherSpeakers={speakers1}
          selection={selection}
          onPick={(id) => update(withPlayer(selection, 2, id))}
          onSortByVoice={(on) =>
            update({ ...selection, closest: on ? 2 : undefined })
          }
        />
      </div>
      {isDemoMode() && selection.closest ? (
        <p className="soft sample-note">
          Only {formatList(playersWithClip)} were really compared. The other
          results are invented.
        </p>
      ) : null}
      <div
        className={`actions step-end ${voice1 && voice2 && !isSameVoice ? "ready" : ""}`}
      >
        {voice1 && voice2 && !isSameVoice ? (
          <Link
            className="button primary"
            to={resultPath({ ...selection, closest: undefined })}
          >
            Compare voices
          </Link>
        ) : (
          <p className="soft">
            {isSameVoice
              ? "That’s the same player in the same demo. Pick another one."
              : voice1 || voice2
                ? `Now pick a player in demo ${voice1 ? 2 : 1}.`
                : "Pick one player in each demo. Not sure who? Pick one, and we’ll show whose voice is closest in the other demo."}
          </p>
        )}
      </div>
    </>
  );
}
