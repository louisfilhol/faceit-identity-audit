// SPDX-License-Identifier: AGPL-3.0-only
import { Link } from "react-router";
import { Notice } from "@/components/Notice";
import { useFriendsStatus, useSaveSchedule } from "@/features/settings/queries";
import { formatInterval } from "@/features/settings/interval";

/** Says whether friend lists are read automatically, and offers to. */
export function AutomaticChecksOffer() {
  const status = useFriendsStatus();
  const save = useSaveSchedule();
  if (!status.data) return null;
  const { enabled, interval_minutes } = status.data.scheduler;

  if (enabled) {
    return (
      <p className="soft">
        Checked automatically {formatInterval(interval_minutes)} while the app
        is running. <Link to="/settings">Change this in Settings</Link>
      </p>
    );
  }
  return (
    <Notice
      title="Keep looking automatically?"
      action={
        <button
          type="button"
          className="button"
          disabled={save.isPending}
          onClick={() => save.mutate({ enabled: true, interval_minutes })}
        >
          Check automatically
        </button>
      }
    >
      <p>
        The friend lists are only read when you press “Check now”. The app can
        do it for you {formatInterval(interval_minutes)}, as long as it is
        running.
      </p>
      {save.isError ? (
        <p className="field-error" role="alert">
          Automatic checks could not be turned on. {save.error.message}
        </p>
      ) : null}
    </Notice>
  );
}
