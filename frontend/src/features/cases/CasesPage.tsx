// SPDX-License-Identifier: AGPL-3.0-only
import { Link } from "react-router";
import { Avatar } from "@/components/Avatar";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { PageHeading } from "@/components/PageHeading";
import type { CaseSummary } from "@/api/types";
import { formatDay, plural } from "@/lib/format";
import { BannedPlayerForm } from "./BannedPlayerForm";
import { HowItWorks } from "./HowItWorks";
import { useCases } from "./queries";

export function CasesPage() {
  const cases = useCases();
  return (
    <>
      <div className="intro">
        <div>
          <PageHeading title="Find a banned player">
            Find a banned player’s new account
          </PageHeading>
          <p className="lead">
            Banned players often come back on a new account, and the same
            friends add it. Watch those friends, and you’ll see which new
            accounts turn up in their lists.
          </p>
        </div>
        <HowItWorks />
      </div>
      {cases.isError ? (
        <LoadError
          title="Your cases could not be loaded"
          error={cases.error}
          onRetry={() => void cases.refetch()}
        />
      ) : cases.isPending ? (
        <Loading>Loading your cases…</Loading>
      ) : cases.data.length === 0 ? (
        <section>
          <h2>Who got banned?</h2>
          <BannedPlayerForm />
        </section>
      ) : (
        <section>
          <h2>Your cases</h2>
          <ul className="cases">
            {cases.data.map((item) => (
              <CaseRow key={item.id} item={item} />
            ))}
          </ul>
          <div className="actions">
            <Link className="button primary" to="/cases/new">
              Start a new case
            </Link>
          </div>
        </section>
      )}
    </>
  );
}

function CaseRow({ item }: { item: CaseSummary }) {
  return (
    <li>
      <Link to={`/cases/${item.id}`}>
        <Avatar account={item.banned} />
        <span className="case-name blue">{item.banned.nickname}</span>
        <span className="soft">
          Banned on {formatDay(item.since)}.{" "}
          {item.watched_count === 1
            ? "You watch 1 friend."
            : `You watch ${item.watched_count} friends.`}
        </span>
        <span className="case-count">
          {item.last_checked === null
            ? "Not checked yet"
            : item.suspect_count === 0
              ? "No suspect yet"
              : plural(item.suspect_count, "suspect")}
        </span>
      </Link>
    </li>
  );
}
