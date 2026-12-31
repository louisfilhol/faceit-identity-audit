// SPDX-License-Identifier: AGPL-3.0-only
import { Loading } from "@/components/Loading";
import { PageHeading } from "@/components/PageHeading";

/** The server has never answered since this page was opened. */
export function OfflinePage() {
  return (
    <>
      <PageHeading title="Not running">The app isn’t running</PageHeading>
      <p className="lead">
        This page is open, but the program behind it on your computer isn’t
        answering.
      </p>
      <ol className="plain-steps">
        <li>Open a terminal in the project folder.</li>
        <li>
          Run <code>./run.sh</code> and leave the terminal open.
        </li>
      </ol>
      <Loading>Trying again every few seconds. No need to reload.</Loading>
    </>
  );
}

/** The server stopped answering while the user was working. */
export function OfflineStrip() {
  return (
    <div className="offline-strip" role="alert">
      <div className="wrap">
        <strong>The app has stopped answering.</strong> Start it again with{" "}
        <code>./run.sh</code>. This page will reconnect by itself.
      </div>
    </div>
  );
}
