// SPDX-License-Identifier: AGPL-3.0-only
import { Link, Navigate, useSearchParams } from "react-router";
import { canRetry } from "@/api/client";
import { Loading } from "@/components/Loading";
import { Notice } from "@/components/Notice";
import { PageHeading } from "@/components/PageHeading";
import type { Comparison } from "@/api/types";
import { isDemoMode } from "@/demo/demoMode";
import { SampleNote } from "@/demo/SampleNote";
import { formatList, plural } from "@/lib/format";
import { AddAnotherDemo } from "./AddAnotherDemo";
import { ClipPlayer } from "./ClipPlayer";
import { ComparisonDetails } from "./ComparisonDetails";
import { nameOf } from "./playerName";
import { useComparison } from "./queries";
import {
  demosPath,
  playersPath,
  readSelection,
  voiceOn,
  type Selection,
} from "./selection";
import {
  advice,
  caution,
  verdictHeadline,
  verdictSentence,
} from "./verdictText";
import { VoiceScale } from "./VoiceScale";

/** Step 3: the answer. */
export function ResultPage() {
  const [params] = useSearchParams();
  const selection = readSelection(params);
  const voice1 = voiceOn(selection, 1);
  const voice2 = voiceOn(selection, 2);
  const comparison = useComparison(voice1, voice2);

  if (!voice1 || !voice2) {
    return <Navigate to={playersPath(selection)} replace />;
  }

  return (
    <>
      {selection.fromCase !== undefined ? (
        <Link className="back" to={`/cases/${selection.fromCase}`}>
          Back to the case
        </Link>
      ) : (
        <Link className="back" to={playersPath(selection)}>
          Change the players
        </Link>
      )}
      {comparison.isPending ? (
        <>
          <PageHeading title="Comparing">Comparing the two voices</PageHeading>
          <Loading>This takes a few seconds.</Loading>
        </>
      ) : comparison.isError ? (
        <>
          <PageHeading title="No answer">
            These voices could not be compared
          </PageHeading>
          <Notice
            tone="problem"
            title={comparison.error.message}
            action={
              <>
                <Link className="button primary" to={playersPath(selection)}>
                  Choose other players
                </Link>
                {canRetry(comparison.error) ? (
                  <button
                    type="button"
                    className="button"
                    onClick={() => void comparison.refetch()}
                  >
                    Try again
                  </button>
                ) : null}
              </>
            }
          />
        </>
      ) : (
        <Answer
          comparison={comparison.data}
          updating={comparison.isFetching}
          selection={selection}
        />
      )}
    </>
  );
}

function Answer({
  comparison,
  updating,
  selection,
}: {
  comparison: Comparison;
  /** A newer answer is on its way. */
  updating: boolean;
  selection: Selection;
}) {
  const { a, b, verdict, position } = comparison;
  const headline = verdictHeadline(comparison);
  return (
    <>
      <p className="who">
        {comparison.warnings.includes("same_account") ? (
          <>
            <b className="blue">{nameOf(a)}</b> in two demos
          </>
        ) : (
          <>
            <b className="blue">{nameOf(a)}</b> and{" "}
            <b className="gold">{nameOf(b)}</b>
          </>
        )}
      </p>
      <PageHeading title={headline} size="answer">
        {headline}
      </PageHeading>
      <p className="lead">{verdictSentence(comparison)}</p>
      <p className="caution">{caution(comparison)}</p>
      <VoiceScale verdict={verdict} position={position} />

      <section>
        <h2>Listen for yourself</h2>
        {a.has_clip || b.has_clip ? (
          <div className="two">
            <ClipPlayer key={`1-${a.steamid}`} voice={a} side={1} />
            <ClipPlayer key={`2-${b.steamid}`} voice={b} side={2} />
          </div>
        ) : (
          <p>
            {isDemoMode()
              ? "These sample players have no recording."
              : "There are no clips to play for these two players."}
          </p>
        )}
        {isDemoMode() ? <SampleNote comparison={comparison} /> : null}
      </section>

      <section className="certainty">
        <h2>How sure is this?</h2>
        <p>{[basedOn(comparison), ...advice(comparison)].join(" ")}</p>
        <AddAnotherDemo comparison={comparison} updating={updating} />
      </section>

      <ComparisonDetails comparison={comparison} />

      <div className="actions end-actions">
        {selection.fromCase !== undefined ? (
          <Link className="button primary" to={`/cases/${selection.fromCase}`}>
            Back to the case
          </Link>
        ) : null}
        <Link
          className={
            selection.fromCase === undefined ? "button primary" : "button"
          }
          to={demosPath({})}
        >
          Compare two other players
        </Link>
        <Link
          className="button"
          to={playersPath({ ...selection, player2: undefined, closest: 2 })}
        >
          Who else in demo 2 sounds like {nameOf(a)}?
        </Link>
      </div>
    </>
  );
}

function basedOn({ a, b, warnings }: Comparison): string {
  if (warnings.includes("same_account")) {
    return "This is based on the two demos you chose.";
  }
  const parts = [a, b].map(
    (voice) => `${plural(voice.recordings, "demo")} of ${nameOf(voice)}`,
  );
  return `This is based on ${formatList(parts)}.`;
}
