// SPDX-License-Identifier: AGPL-3.0-only
import { Link } from "react-router";
import { Avatar } from "@/components/Avatar";
import type { BanCase, Suspect } from "@/api/types";
import { formatDay } from "@/lib/format";
import { whySuspect } from "./suspectText";

export function SuspectRow({
  suspect,
  banCase,
  onDismiss,
}: {
  suspect: Suspect;
  banCase: BanCase;
  onDismiss: (dismissed: boolean) => void;
}) {
  return (
    <li className="suspect">
      <Avatar account={suspect} size="large" />
      <div className="suspect-text">
        <h2 className="gold">{suspect.nickname}</h2>
        <p>{whySuspect(suspect, banCase)}</p>
        <details>
          <summary>
            Details
            <span className="visually-hidden"> about {suspect.nickname}</span>
          </summary>
          <ul className="facts">
            {suspect.added_by.map((link) => (
              <li key={link.guid}>
                {link.was_there_at_first_check
                  ? `Already in ${link.nickname}’s friends when we first looked, on ${formatDay(link.seen_at)}.`
                  : `Added by ${link.nickname}, seen on ${formatDay(link.seen_at)}.`}
              </li>
            ))}
            {suspect.account_created_at ? (
              <li>
                Account created on {formatDay(suspect.account_created_at)}.
              </li>
            ) : null}
            {suspect.steamid ? <li>SteamID {suspect.steamid}</li> : null}
          </ul>
        </details>
      </div>
      <div className="suspect-actions">
        {suspect.dismissed ? (
          <button
            type="button"
            className="button"
            aria-label={`Put back ${suspect.nickname}`}
            onClick={() => onDismiss(false)}
          >
            Put back
          </button>
        ) : (
          <>
            <Link
              className="button primary"
              to={`/cases/${banCase.id}/voice/${encodeURIComponent(suspect.guid)}`}
              aria-label={`Compare voices with ${suspect.nickname}`}
            >
              Compare voices
            </Link>
            <button
              type="button"
              className="button"
              aria-label={`Not them: ${suspect.nickname}`}
              onClick={() => onDismiss(true)}
            >
              Not them
            </button>
          </>
        )}
      </div>
    </li>
  );
}
