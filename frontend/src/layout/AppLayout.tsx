// SPDX-License-Identifier: AGPL-3.0-only
import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation } from "react-router";
import { isDemoMode } from "@/demo/demoMode";
import { DemoBanner } from "./DemoBanner";
import { OfflinePage, OfflineStrip } from "./Offline";
import { useHealth } from "./useHealth";

const COMPARE_PATHS = ["/", "/players", "/result"];

export function AppLayout() {
  const mainRef = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const { offline, hasAnswered } = useHealth();
  const queryClient = useQueryClient();
  const wasOffline = useRef(false);

  // Reload what failed while the server was down, once it answers again.
  useEffect(() => {
    if (wasOffline.current && !offline) {
      void queryClient.refetchQueries({
        predicate: (query) => query.state.status === "error",
      });
    }
    wasOffline.current = offline;
  }, [offline, queryClient]);

  return (
    <>
      <button
        type="button"
        className="skip-link"
        onClick={() => mainRef.current?.focus()}
      >
        Skip to content
      </button>
      {isDemoMode() ? <DemoBanner /> : null}
      <header className="site-header">
        <div className="wrap">
          <NavLink to="/" className="wordmark" aria-current={undefined}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path className="blue" d="M4 9v6M9 4.5v15" />
              <path className="gold" d="M15 4.5v15M20 9v6" />
            </svg>
            FACEIT Identity Audit
          </NavLink>
          <nav aria-label="Main">
            <NavLink
              to="/"
              className={COMPARE_PATHS.includes(pathname) ? "active" : ""}
              aria-current={
                COMPARE_PATHS.includes(pathname) ? "page" : undefined
              }
            >
              Compare voices
            </NavLink>
            <NavLink to="/cases">Find a banned player</NavLink>
            <NavLink to="/settings">Settings</NavLink>
          </nav>
        </div>
      </header>
      {offline && hasAnswered ? <OfflineStrip /> : null}
      <main ref={mainRef} tabIndex={-1} className="wrap">
        {offline && !hasAnswered ? <OfflinePage /> : <Outlet />}
      </main>
    </>
  );
}
