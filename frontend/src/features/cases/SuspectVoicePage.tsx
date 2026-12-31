// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { Link, Navigate, useParams } from "react-router";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { Notice } from "@/components/Notice";
import { PageHeading } from "@/components/PageHeading";
import type { BanCase, Suspect } from "@/api/types";
import { DemoSlot } from "@/features/compare/DemoSlot";
import {
  useRecordingOf,
  useSpeakers,
  type Recording,
} from "@/features/compare/queries";
import { demosPath, resultPath } from "@/features/compare/selection";
import { formatTalkTime } from "@/lib/format";
import { useCase } from "./queries";

/** From a suspect to the comparison: finds a demo of both players, or says
 * which one is missing. */
export function SuspectVoicePage() {
  const params = useParams();
  const id = Number(params.id);
  const banCase = useCase(id);
  const suspect = banCase.data?.suspects.find((s) => s.guid === params.guid);
  return (
    <>
      <Link className="back" to={`/cases/${id}`}>
        Back to the case
      </Link>
      {banCase.data && suspect ? (
        <FindRecordings banCase={banCase.data} suspect={suspect} />
      ) : (
        <>
          <PageHeading title="Compare voices">Compare voices</PageHeading>
          {banCase.isError ? (
            <LoadError
              title="This case could not be loaded"
              error={banCase.error}
              onRetry={() => void banCase.refetch()}
            />
          ) : banCase.isPending ? (
            <Loading>Loading the case…</Loading>
          ) : (
            <Notice title="This account is no longer a suspect in this case" />
          )}
        </>
      )}
    </>
  );
}

function FindRecordings({
  banCase,
  suspect,
}: {
  banCase: BanCase;
  suspect: Suspect;
}) {
  const { banned } = banCase;
  const bannedRecording = useRecordingOf(banned.steamid);
  const suspectRecording = useRecordingOf(suspect.steamid);
  const one = bannedRecording.data;
  const two = suspectRecording.data;

  if (one?.speaker.usable && two?.speaker.usable) {
    return (
      <Navigate
        replace
        to={resultPath({
          demo1: one.demo.demo_id,
          player1: one.speaker.steamid,
          demo2: two.demo.demo_id,
          player2: two.speaker.steamid,
          fromCase: banCase.id,
        })}
      />
    );
  }

  const failed = [bannedRecording, suspectRecording].find((r) => r.isError);
  const searching = bannedRecording.isLoading || suspectRecording.isLoading;
  if (failed || searching) {
    return (
      <>
        <PageHeading title="Compare voices">Compare voices</PageHeading>
        {failed?.error ? (
          <LoadError
            title="Your demos could not be searched"
            error={failed.error}
            onRetry={() => void failed.refetch()}
          />
        ) : (
          <Loading>
            Looking for {banned.nickname} and {suspect.nickname} in your demos…
          </Loading>
        )}
      </>
    );
  }

  const missing = [
    ...(one?.speaker.usable ? [] : [banned.nickname]),
    ...(two?.speaker.usable ? [] : [suspect.nickname]),
  ];
  return (
    <>
      <PageHeading title="A recording is missing">
        {missing.length === 1
          ? `We need to hear ${missing[0]}`
          : "We need to hear both players"}
      </PageHeading>
      <p className="lead">
        {missing.length === 1
          ? `Add a demo of a match where ${missing[0]} talks. The voices are compared as soon as it is analysed.`
          : "Add one demo where each of them talks. The voices are compared as soon as both are analysed."}
      </p>
      <div className="two">
        <RecordingSlot
          nickname={banned.nickname}
          steamid={banned.steamid}
          recording={bannedRecording}
          tone="blue"
        />
        <RecordingSlot
          nickname={suspect.nickname}
          steamid={suspect.steamid}
          recording={suspectRecording}
          tone="gold"
        />
      </div>
      <section>
        <h2>Where to get a demo</h2>
        <p>
          Open the player’s profile on FACEIT, open one of their matches, and
          download the demo from the match page. Pick a recent match: older
          demos are deleted by FACEIT.
        </p>
      </section>
    </>
  );
}

function RecordingSlot({
  nickname,
  steamid,
  recording,
  tone,
}: {
  nickname: string;
  steamid: string | null;
  recording: UseQueryResult<Recording | null>;
  tone: "blue" | "gold";
}) {
  const [addedDemoId, setAddedDemoId] = useState<number>();
  const added = useSpeakers(addedDemoId);
  const { data } = recording;

  if (data?.speaker.usable) {
    return (
      <section className={`slot ${tone}`} aria-label={nickname}>
        <div className="slot-box chosen">
          <p className="drop-title">{nickname}</p>
          <p>
            We have this voice: {formatTalkTime(data.speaker.speech_sec)} in{" "}
            <span className="file-name">{data.demo.name}</span>
          </p>
        </div>
      </section>
    );
  }

  return (
    <div>
      {steamid === null ? (
        <Notice title={`We can’t recognise ${nickname} by ourselves`}>
          <p>
            FACEIT doesn’t say which Steam account this player uses. If you know
            their name in a demo,{" "}
            <Link to={demosPath({})}>pick the players yourself</Link>.
          </p>
        </Notice>
      ) : (
        <>
          {added.data ? (
            <p className="slot-error" role="alert">
              {data
                ? `${nickname} talks too little in ${added.data.name} (${formatTalkTime(data.speaker.speech_sec)}). Try another match.`
                : `${nickname} doesn’t talk in ${added.data.name}. Try another of their matches.`}
            </p>
          ) : data ? (
            <p className="slot-error">
              {nickname} only talks for{" "}
              {formatTalkTime(data.speaker.speech_sec)} in {data.demo.name},
              which is too little to compare.
            </p>
          ) : null}
          <DemoSlot
            slot={`voice-${steamid}`}
            title={`A demo where ${nickname} talks`}
            tone={tone}
            onChange={setAddedDemoId}
          />
        </>
      )}
    </div>
  );
}
