// SPDX-License-Identifier: AGPL-3.0-only
import { isDemoOnlyBuild } from "@/demo/demoMode";

/** Always visible in demo mode, so nobody takes these players for real ones. */
export function DemoBanner() {
  return (
    <aside className="demo-banner" aria-label="About this version">
      <div className="wrap">
        <p>
          <strong>This is a sample version.</strong> The players are invented
          and nothing is saved.
        </p>
        {isDemoOnlyBuild() ? null : (
          <a href={window.location.pathname}>Open the real app</a>
        )}
      </div>
    </aside>
  );
}
