// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import { useNavigate } from "react-router";
import type { BanCase } from "@/api/types";
import { today } from "@/lib/format";
import { DateField } from "./DateField";
import { useDeleteCase, useUpdateCase } from "./queries";

/** The day of the ban, and the end of the case. */
export function CaseSettings({ banCase }: { banCase: BanCase }) {
  const navigate = useNavigate();
  const update = useUpdateCase(banCase.id);
  const remove = useDeleteCase(banCase.id);
  const [since, setSince] = useState(banCase.since);
  const [confirming, setConfirming] = useState(false);
  const isValid = since !== "" && since <= today();

  return (
    <details className="case-settings">
      <summary>Change the date or delete this case</summary>
      <DateField
        label={`When was ${banCase.banned.nickname} banned?`}
        value={since}
        error={
          !isValid
            ? "Choose a day that is not in the future."
            : (update.error?.message ?? null)
        }
        onChange={setSince}
      />
      <div className="actions">
        <button
          type="button"
          className="button"
          disabled={!isValid || since === banCase.since || update.isPending}
          onClick={() => update.mutate({ since })}
        >
          Save the date
        </button>
        {confirming ? (
          <>
            <button
              type="button"
              className="button danger"
              disabled={remove.isPending}
              onClick={() =>
                remove.mutate(undefined, {
                  onSuccess: () => void navigate("/cases"),
                })
              }
            >
              Yes, delete this case
            </button>
            <button
              type="button"
              className="button"
              onClick={() => setConfirming(false)}
            >
              Keep it
            </button>
          </>
        ) : (
          <button
            type="button"
            className="button"
            onClick={() => setConfirming(true)}
          >
            Delete this case
          </button>
        )}
      </div>
      {remove.isError ? (
        <p className="field-error" role="alert">
          The case was not deleted. {remove.error.message}
        </p>
      ) : null}
    </details>
  );
}
