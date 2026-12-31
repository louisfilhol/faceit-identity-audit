// SPDX-License-Identifier: AGPL-3.0-only
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import { PageHeading } from "@/components/PageHeading";
import { FriendPicker } from "./FriendPicker";
import { useCreateCase, usePlayer } from "./queries";

/** Step 2 of a case: whose friend lists to watch. */
export function NewCaseFriendsPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const nickname = params.get("player");
  const since = params.get("since");
  const player = usePlayer(nickname);
  const create = useCreateCase();

  if (!nickname || !since) return <Navigate to="/cases/new" replace />;

  return (
    <>
      <Link className="back" to={`/cases/new?${params}`}>
        Change the banned player
      </Link>
      <PageHeading title="Choose friends to watch">
        Which friends do you want to watch?
      </PageHeading>
      <p className="lead">
        Pick the people most likely to add{" "}
        <b className="blue">{player.data?.nickname ?? nickname}</b>’s new
        account: close friends and regular teammates. Only public friend lists
        are read.
      </p>
      {player.isError ? (
        <LoadError
          title="This player could not be loaded"
          error={player.error}
          onRetry={() => void player.refetch()}
        />
      ) : player.isPending ? (
        <Loading>Loading the player…</Loading>
      ) : (
        <FriendPicker
          banned={player.data}
          submitLabel="Start watching"
          saving={create.isPending}
          error={create.error}
          onSubmit={(watched) =>
            create.mutate(
              {
                banned_guid: player.data.guid,
                since,
                watched_guids: watched.map((account) => account.guid),
              },
              { onSuccess: ({ id }) => void navigate(`/cases/${id}`) },
            )
          }
        />
      )}
    </>
  );
}
