// SPDX-License-Identifier: AGPL-3.0-only
import { Link, useNavigate, useParams } from "react-router";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { PageHeading } from "@/components/PageHeading";
import { FriendPicker } from "./FriendPicker";
import { useCase, useUpdateCase } from "./queries";

/** Changes who is watched in an existing case. */
export function WatchedPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const banCase = useCase(id);
  const update = useUpdateCase(id);
  return (
    <>
      <Link className="back" to={`/cases/${id}`}>
        Back to the case
      </Link>
      <PageHeading title="Change who you watch">
        Which friends do you want to watch?
      </PageHeading>
      {banCase.isError ? (
        <LoadError
          title="This case could not be loaded"
          error={banCase.error}
          onRetry={() => void banCase.refetch()}
        />
      ) : banCase.isPending ? (
        <Loading>Loading the case…</Loading>
      ) : (
        <FriendPicker
          banned={banCase.data.banned}
          initial={banCase.data.watched}
          submitLabel="Save"
          saving={update.isPending}
          error={update.error}
          onSubmit={(watched) =>
            update.mutate(
              { watched_guids: watched.map((account) => account.guid) },
              { onSuccess: () => void navigate(`/cases/${id}`) },
            )
          }
        />
      )}
    </>
  );
}
