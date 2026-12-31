// SPDX-License-Identifier: AGPL-3.0-only
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { isNotFound } from "@/api/client";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { Notice } from "@/components/Notice";
import { PageHeading } from "@/components/PageHeading";
import type { BanCase } from "@/api/types";
import { formatAgo, formatDay, plural } from "@/lib/format";
import { AutomaticChecksOffer } from "./AutomaticChecksOffer";
import { CaseSettings } from "./CaseSettings";
import { useCase, useCheckCase, useDismissSuspect } from "./queries";
import { accountsToCheck } from "./suspectText";
import { SuspectRow } from "./SuspectRow";
import { WatchedPeople } from "./WatchedPeople";

export function CasePage() {
  const id = Number(useParams().id);
  const banCase = useCase(id);

  if (banCase.data) return <Case key={id} banCase={banCase.data} />;
  return (
    <>
      <BackToCases />
      <PageHeading title="Case">Case</PageHeading>
      {banCase.isError ? (
        <LoadError
          title={
            isNotFound(banCase.error)
              ? "This case no longer exists"
              : "This case could not be loaded"
          }
          error={banCase.error}
          onRetry={
            isNotFound(banCase.error) ? undefined : () => void banCase.refetch()
          }
        />
      ) : (
        <Loading>Loading the case…</Loading>
      )}
    </>
  );
}

function BackToCases() {
  return (
    <Link className="back" to="/cases">
      Back to your cases
    </Link>
  );
}

function Case({ banCase }: { banCase: BanCase }) {
  const { id, banned, since, watched, last_checked } = banCase;
  const check = useCheckCase(id);
  const dismiss = useDismissSuspect(id);
  const [justDismissed, setJustDismissed] = useState<string | null>(null);

  // A new case has never been checked: do it now rather than ask.
  const started = useRef(false);
  const { mutate: runCheck } = check;
  useEffect(() => {
    if (last_checked !== null || started.current) return;
    started.current = true;
    runCheck();
  }, [last_checked, runCheck]);

  const suspects = banCase.suspects.filter((s) => !s.dismissed);
  const setAside = banCase.suspects.filter((s) => s.dismissed);
  const undo = setAside.find((s) => s.guid === justDismissed);

  const setDismissed = (guid: string, dismissed: boolean) => {
    setJustDismissed(dismissed ? guid : null);
    dismiss.mutate({ guid, dismissed });
  };

  // The server only counts a check in which at least one list could be read.
  const neverRead = last_checked === null;
  let headline = accountsToCheck(0);
  let lead = `When someone you watch adds an account that could be ${banned.nickname}’s, it will show up here.`;
  if (suspects.length > 0) {
    headline = accountsToCheck(suspects.length);
    lead =
      suspects.length === 1
        ? "This account turned up in the friend lists you watch. That is a lead, not proof: compare the voices next."
        : "These accounts turned up in the friend lists you watch, most likely first. That is a lead, not proof: compare the voices next.";
  } else if (neverRead && (check.isIdle || check.isPending)) {
    headline = "Reading the friend lists";
    lead = "Looking at who the people you watch have as friends today.";
  } else if (neverRead) {
    headline = "Nothing could be read yet";
    lead =
      "Without the friend lists there is nothing to show. Try again in a few minutes.";
  }

  return (
    <>
      <BackToCases />
      <p className="who">
        <b className="blue">{banned.nickname}</b>, banned on{" "}
        <span className="nowrap">{formatDay(since)}</span>
      </p>
      <PageHeading title={`${banned.nickname}: ${headline}`} size="answer">
        {headline}
      </PageHeading>
      <p className="lead">{lead}</p>

      <div className="check-bar">
        {check.isPending ? (
          <Loading>
            Reading {plural(watched.length, "friend list")} on FACEIT. This
            usually takes 10 to 40 seconds.
          </Loading>
        ) : (
          <>
            <button
              type="button"
              className="button"
              onClick={() => check.mutate()}
            >
              Check now
            </button>
            {last_checked ? (
              <p className="soft">Last checked {formatAgo(last_checked)}</p>
            ) : null}
          </>
        )}
      </div>
      {check.isError ? (
        <Notice tone="problem" title="The friend lists could not be checked">
          <p>{check.error.message}</p>
        </Notice>
      ) : null}
      {dismiss.isError ? (
        <Notice tone="problem" title="Your choice was not saved">
          <p>{dismiss.error.message}</p>
        </Notice>
      ) : null}

      {undo ? (
        <p className="undo" role="status">
          {undo.nickname} was moved to “Not them”.{" "}
          <button
            type="button"
            className="text-button"
            onClick={() => setDismissed(undo.guid, false)}
          >
            Undo
          </button>
        </p>
      ) : null}
      {suspects.length > 0 ? (
        <ol
          className="suspects"
          aria-label="Accounts to check, most likely first"
        >
          {suspects.map((suspect) => (
            <SuspectRow
              key={suspect.guid}
              suspect={suspect}
              banCase={banCase}
              onDismiss={(dismissed) => setDismissed(suspect.guid, dismissed)}
            />
          ))}
        </ol>
      ) : null}
      <AutomaticChecksOffer />
      {setAside.length > 0 ? (
        <details className="set-aside">
          <summary>Not them ({setAside.length})</summary>
          <ul className="suspects">
            {setAside.map((suspect) => (
              <SuspectRow
                key={suspect.guid}
                suspect={suspect}
                banCase={banCase}
                onDismiss={(dismissed) => setDismissed(suspect.guid, dismissed)}
              />
            ))}
          </ul>
        </details>
      ) : null}
      <WatchedPeople banCase={banCase} />
      <CaseSettings banCase={banCase} />
    </>
  );
}
