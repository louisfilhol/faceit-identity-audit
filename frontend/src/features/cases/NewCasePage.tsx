// SPDX-License-Identifier: AGPL-3.0-only
import { Link } from "react-router";
import { PageHeading } from "@/components/PageHeading";
import { BannedPlayerForm } from "./BannedPlayerForm";

export function NewCasePage() {
  return (
    <>
      <Link className="back" to="/cases">
        Back to your cases
      </Link>
      <PageHeading title="Start a case">Who got banned?</PageHeading>
      <p className="lead">
        Next, you’ll choose which of their friends to watch.
      </p>
      <BannedPlayerForm />
    </>
  );
}
