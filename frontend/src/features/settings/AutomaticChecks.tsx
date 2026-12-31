// SPDX-License-Identifier: AGPL-3.0-only
import { Loading } from "@/components/Loading";
import { LoadError } from "@/components/LoadError";
import type { FriendsStatus } from "@/api/types";
import { formatInterval } from "./interval";
import { useFriendsStatus, useSaveSchedule } from "./queries";

const INTERVALS = [5, 15, 30, 60, 360, 1440];

export function AutomaticChecks() {
  const status = useFriendsStatus();
  return (
    <section>
      <h2>Automatic checks</h2>
      <p>
        The app can read the friend lists of the people you watch by itself, as
        long as it is running on this computer.
      </p>
      {status.isError ? (
        <LoadError
          title="This setting could not be loaded"
          error={status.error}
          onRetry={() => void status.refetch()}
        />
      ) : status.isPending ? (
        <Loading>Loading…</Loading>
      ) : (
        <ScheduleForm scheduler={status.data.scheduler} />
      )}
    </section>
  );
}

function ScheduleForm({
  scheduler,
}: {
  scheduler: FriendsStatus["scheduler"];
}) {
  const save = useSaveSchedule();
  // Show the new choice at once, and the old one again if saving fails.
  const { enabled, interval_minutes } =
    save.isPending && save.variables ? save.variables : scheduler;
  // Someone may have typed another number in the configuration file.
  const intervals = [...new Set([...INTERVALS, interval_minutes])].sort(
    (a, b) => a - b,
  );
  return (
    <>
      <label className="switch">
        <input
          type="checkbox"
          role="switch"
          checked={enabled}
          disabled={save.isPending}
          onChange={(event) =>
            save.mutate({ enabled: event.target.checked, interval_minutes })
          }
        />
        <span>Check automatically</span>
      </label>
      <div className="field">
        <label htmlFor="check-interval">How often</label>
        <select
          id="check-interval"
          value={interval_minutes}
          disabled={!enabled || save.isPending}
          onChange={(event) =>
            save.mutate({
              enabled,
              interval_minutes: Number(event.target.value),
            })
          }
        >
          {intervals.map((minutes) => (
            <option key={minutes} value={minutes}>
              {formatInterval(minutes)}
            </option>
          ))}
        </select>
      </div>
      {save.isError ? (
        <p className="field-error" role="alert">
          This was not saved. {save.error.message}
        </p>
      ) : save.isSuccess ? (
        <p role="status">
          {enabled
            ? `Saved. Friend lists are read ${formatInterval(interval_minutes)}.`
            : "Saved. Friend lists are only read when you ask."}
        </p>
      ) : enabled && scheduler.last_error ? (
        <p className="field-error">
          The last automatic check failed. {scheduler.last_error}
        </p>
      ) : null}
    </>
  );
}
