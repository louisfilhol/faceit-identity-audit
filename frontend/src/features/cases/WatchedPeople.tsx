// SPDX-License-Identifier: AGPL-3.0-only
import { Link } from "react-router";
import { Avatar } from "@/components/Avatar";
import type { BanCase } from "@/api/types";
import { plural } from "@/lib/format";

/** Whose lists are read, and which could not be. */
export function WatchedPeople({ banCase }: { banCase: BanCase }) {
  const { id, watched } = banCase;
  return (
    <section>
      <h2>People you watch</h2>
      <ul className="watched">
        {watched.map((person) => (
          <li key={person.guid}>
            <Avatar account={person} />
            <span className="friend-name">{person.nickname}</span>
            {person.error ? (
              <span className="field-error">
                Could not be read last time. {person.error}
              </span>
            ) : person.friend_count !== null ? (
              <span className="soft">
                {plural(person.friend_count, "friend")}
              </span>
            ) : null}
          </li>
        ))}
      </ul>
      <Link className="button" to={`/cases/${id}/watched`}>
        Change who you watch
      </Link>
    </section>
  );
}
