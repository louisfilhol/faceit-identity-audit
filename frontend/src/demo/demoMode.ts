// SPDX-License-Identifier: AGPL-3.0-only
/** Read-only demo mode for showcasing the UI without any private data.
 *
 * Activation is explicit and visible: either the URL contains `?demo=1`
 * (e.g. http://127.0.0.1:8000/?demo=1#/overview), or the bundle was built with
 * `VITE_DEMO_ONLY=1` for static hosting. A banner is always shown, and demo
 * requests never reach a server — the client answers them from these fixtures
 * or fails locally.
 */

import type { VerifyEvidence } from "@/api/types";
import * as fx from "./fixtures";

export function isDemoMode(): boolean {
  if (import.meta.env.VITE_DEMO_ONLY === "1") return true;
  try {
    return new URLSearchParams(window.location.search).get("demo") === "1";
  } catch {
    return false;
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** The comparison the Voice page opens on; null outside demo mode. */
export function demoInitialComparison(): VerifyEvidence | null {
  return isDemoMode() ? fx.demoVerify(...fx.demoLinkedVoices) : null;
}

/** Resolve a demo response for a request, or null when unknown. */
export function demoResponse(
  path: string,
  method: string,
  json?: unknown,
): Response | null {
  if (method !== "GET") {
    // These two only read: they compute a result from the request body.
    if (path === "/api/voice/verify") {
      const { steamid_a, steamid_b } = json as Record<string, string>;
      const evidence = fx.demoVerify(steamid_a ?? "", steamid_b ?? "");
      return evidence
        ? jsonResponse(evidence)
        : jsonResponse(
            { detail: "The demo only knows the voices in the library below." },
            404,
          );
    }
    if (path === "/api/voice/match") {
      const { steamid, k } = json as { steamid: string; k: number };
      return jsonResponse(fx.demoMatch(steamid, k));
    }
    // Writes are acknowledged but not applied — demo mode is read-only.
    if (path === "/api/friends/config") {
      return jsonResponse({
        ok: true,
        used_file: "demo",
        accounts: fx.demoConfig.accounts.length,
      });
    }
    if (path === "/api/friends/scheduler") {
      return jsonResponse({
        ok: true,
        scheduler: fx.demoFriendsStatus.scheduler,
      });
    }
    if (path === "/api/friends/check") {
      return jsonResponse({
        results: fx.demoConfig.accounts.map((a) => ({
          label: a.label ?? "",
          ok: true,
          added: 0,
          removed: 0,
        })),
      });
    }
    if (path === "/api/voice/ingest") {
      return jsonResponse({
        job_id: "demo-job",
        status: "completed",
        deduplicated: false,
        status_url: "/api/voice/ingest/demo-job",
      });
    }
    // No catch-all: a made-up success would crash the caller later on.
    return null;
  }

  if (path === "/api/health") return jsonResponse(fx.demoHealth);
  if (path === "/api/friends/status") return jsonResponse(fx.demoFriendsStatus);
  if (path === "/api/friends/config") return jsonResponse(fx.demoConfig);
  if (path.startsWith("/api/friends/events"))
    return jsonResponse(fx.demoEvents);
  if (path === "/api/friends/snapshots") return jsonResponse(fx.demoSnapshots);
  if (path === "/api/friends/overlap") return jsonResponse(fx.demoOverlapList);
  if (path.startsWith("/api/friends/resolve")) {
    const q = new URLSearchParams(path.split("?")[1] ?? "").get("q") ?? "";
    return jsonResponse({
      guid: `demo-guid-${encodeURIComponent(q) || "empty"}`,
      nickname: q,
      country: null,
      avatar: null,
      resolved: true,
    });
  }
  const overlapDetail = path.match(
    /^\/api\/friends\/overlap\/([^/]+)\/([^/]+)$/,
  );
  if (overlapDetail) {
    const detail = fx.demoOverlapDetail(
      decodeURIComponent(overlapDetail[1] ?? ""),
      decodeURIComponent(overlapDetail[2] ?? ""),
    );
    return detail
      ? jsonResponse(detail)
      : jsonResponse({ detail: "unknown demo account pair" }, 404);
  }
  if (path === "/api/voice/players") return jsonResponse(fx.demoPlayers);
  if (path.startsWith("/api/voice/ingest")) {
    return jsonResponse({
      job_id: "demo-job",
      status: "completed",
      deduplicated: false,
      status_url: "/api/voice/ingest/demo-job",
      filename: "demo_match.dem",
      demo_id: 1,
      result: {
        demo_id: 1,
        players: fx.demoPlayers.map((p) => ({
          steamid: p.steamid,
          nickname: p.nickname,
          status: "embedded",
        })),
      },
      error: null,
      progress: {
        phase: "completed",
        current: fx.demoPlayers.length,
        total: fx.demoPlayers.length,
        percent: 100,
        players: [],
        message: "Ingest complete (demo)",
      },
    });
  }
  const cluster = path.match(/^\/api\/voice\/demo\/(\d+)\/cluster$/);
  if (cluster) return jsonResponse(fx.demoCluster);
  return null;
}
