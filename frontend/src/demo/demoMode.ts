// SPDX-License-Identifier: AGPL-3.0-only
/** Demo mode shows the app with invented players and without a server.
 *
 * It is on when the address contains `?demo=1`, or in a build made with
 * `VITE_DEMO_ONLY=1` for static hosting. A banner is always shown, and no
 * request ever leaves for `/api` (see demoServer.ts).
 */

export function isDemoOnlyBuild(): boolean {
  return import.meta.env.VITE_DEMO_ONLY === "1";
}

export function isDemoMode(): boolean {
  return (
    isDemoOnlyBuild() ||
    new URLSearchParams(window.location.search).get("demo") === "1"
  );
}

/** What to type in demo mode, where only a few players exist. */
export const demoBannedPlayer = "osprey";
