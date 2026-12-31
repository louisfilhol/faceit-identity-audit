// SPDX-License-Identifier: AGPL-3.0-only
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as friends from "@/api/friends";
import * as voice from "@/api/voice";
import { fetchHealth } from "@/api/health";
import { computeOverlaps } from "@/features/overview/overlap";
import { demoInitialComparison, demoResponse, isDemoMode } from "./demoMode";

const ALPHA = "76561197960000001";
const BRAVO = "76561197960000002";
const CHARLIE = "76561197960000003";

afterEach(() => {
  window.history.replaceState(null, "", "/");
  vi.unstubAllEnvs();
});

describe("demo mode activation", () => {
  it("is off by default and never activates on its own", () => {
    expect(isDemoMode()).toBe(false);
    expect(demoInitialComparison()).toBeNull();
  });

  it("is always on in a build made with VITE_DEMO_ONLY=1", () => {
    vi.stubEnv("VITE_DEMO_ONLY", "1");
    expect(isDemoMode()).toBe(true);
  });

  it("activates only with an explicit ?demo=1 parameter", () => {
    window.history.replaceState(null, "", "/?demo=1#/overview");
    expect(isDemoMode()).toBe(true);
  });

  it("stays off for arbitrary other parameters", () => {
    window.history.replaceState(null, "", "/?demo=0#/overview");
    expect(isDemoMode()).toBe(false);
    window.history.replaceState(null, "", "/?other=1#/overview");
    expect(isDemoMode()).toBe(false);
  });
});

describe("demo responses", () => {
  // Go through the real API functions: every endpoint they can call must be
  // answered locally, with the payload its caller reads.
  beforeEach(() => {
    window.history.replaceState(null, "", "/?demo=1");
  });

  const file = new File(["x"], "demo_match.dem");
  const guidA = "demo-guid-alpha";
  const guidB = "demo-guid-bravo";
  const inThree = (item: object) => [item, item, item];

  it.each<[string, () => Promise<unknown>, object]>([
    ["health", fetchHealth, { status: "ok", voice_available: true }],
    [
      "status",
      friends.fetchFriendsStatus,
      { accounts: 3, scheduler: { active: true } },
    ],
    [
      "config",
      friends.fetchFriendsConfig,
      { accounts: inThree({ guid: expect.any(String) }) },
    ],
    [
      "save config",
      () =>
        friends.saveFriendsConfig({
          discord_webhook: "",
          discord_ping: "",
          accounts: [],
        }),
      { ok: true, used_file: "demo", accounts: 3 },
    ],
    [
      "save scheduler",
      () => friends.saveScheduler({ enabled: true, interval_minutes: 5 }),
      { ok: true, scheduler: { active: true, interval_minutes: 5 } },
    ],
    [
      "check",
      friends.runFriendsCheck,
      { results: inThree({ ok: true, added: 0, removed: 0 }) },
    ],
    [
      "resolve",
      () => friends.resolveAccount("demo_alpha"),
      { nickname: "demo_alpha", resolved: true },
    ],
    [
      "overlap detail",
      () => friends.fetchOverlapDetail(guidA, guidB),
      { a: { guid: guidA }, b: { guid: guidB }, common_count: 4 },
    ],
    [
      "players",
      voice.fetchPlayers,
      inThree({ steamid: expect.any(String), clip_count: expect.any(Number) }),
    ],
    [
      "ingest",
      () => voice.uploadDemo(file),
      { job_id: "demo-job", status: "completed" },
    ],
    [
      "ingest job",
      () => voice.fetchIngestJob("demo-job"),
      { status: "completed", result: { demo_id: 1 } },
    ],
    [
      "verify",
      () => voice.verifyPair(ALPHA, CHARLIE),
      {
        a: { nickname: "demo_alpha" },
        b: { nickname: "demo_charlie" },
        verdict: "different",
      },
    ],
    [
      "match",
      () => voice.matchVoice(ALPHA, 10),
      {
        threshold: 0.5,
        matches: [
          { nickname: "demo_bravo", verdict: "inconclusive" },
          { nickname: "demo_charlie", verdict: "different" },
        ],
      },
    ],
    [
      "cluster",
      () => voice.fetchCluster(1),
      { groups: [[{ steamid: ALPHA }, {}], [{}]] },
    ],
  ])("%s has the expected payload", async (_name, call, expected) => {
    await expect(call()).resolves.toMatchObject(expected);
  });

  it("fails on an unknown voice instead of showing another pair's score", async () => {
    await expect(voice.verifyPair(ALPHA, "123")).rejects.toThrow(
      /only knows the voices/,
    );
  });

  it("does not acknowledge writes it has no fixture for", () => {
    expect(demoResponse("/api/unknown", "POST")).toBeNull();
    expect(demoResponse("/api/voice/unknown", "PUT")).toBeNull();
  });
});

describe("demo story", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/?demo=1");
  });

  it("reports the same friend counts on every endpoint", async () => {
    const { event_count } = await friends.fetchFriendsStatus();
    const { events } = await friends.fetchEvents();
    expect(event_count).toBe(events.length);

    const { snapshots } = await friends.fetchSnapshots();
    const { accounts, pairs } = await friends.fetchOverlapList();
    for (const account of accounts) {
      expect(account.friend_count).toBe(
        snapshots.filter((s) => s.account_id === account.guid).length,
      );
    }

    for (const pair of pairs) {
      // Recount with the function the Overview page uses.
      const shared = computeOverlaps(
        snapshots.filter((s) =>
          [pair.guid_a, pair.guid_b].includes(s.account_id),
        ),
        (guid) => guid,
      ).map((o) => o.friend_id);
      const detail = await friends.fetchOverlapDetail(pair.guid_a, pair.guid_b);
      expect(pair.common).toBe(shared.length);
      expect(detail.common_count).toBe(shared.length);
      expect(detail.common_friends.map((f) => f.friend_id).sort()).toEqual(
        shared.sort(),
      );
      expect(detail.timeline.at(-1)?.overlap).toBe(shared.length);
    }
  });

  it("links demo_alpha and demo_bravo only", async () => {
    const { pairs } = await friends.fetchOverlapList();
    expect(pairs.map((p) => [p.label_a, p.label_b, p.common])).toEqual([
      ["demo_alpha", "demo_bravo", 4],
      ["demo_alpha", "demo_charlie", 0],
      ["demo_bravo", "demo_charlie", 0],
    ]);
    const { timeline } = await friends.fetchOverlapDetail(
      "demo-guid-alpha",
      "demo-guid-bravo",
    );
    // Shared friends appear one by one while both accounts are watched.
    expect([...new Set(timeline.map((p) => p.overlap))]).toEqual([1, 2, 3, 4]);
  });

  it("has a voice profile for every watched account", async () => {
    const { accounts } = await friends.fetchFriendsConfig();
    const players = await voice.fetchPlayers();
    expect(players.map((p) => p.nickname)).toEqual(
      accounts.map((a) => a.label),
    );
  });

  it("opens on an inconclusive result that its own numbers support", () => {
    const evidence = demoInitialComparison();
    if (!evidence) throw new Error("demo mode must have a comparison");
    expect(evidence.a.steamid).toBe(ALPHA);
    expect(evidence.b.steamid).toBe(BRAVO);
    expect(evidence.verdict).toBe("inconclusive");
    expect(evidence.same_speaker).toBeNull();
    expect(evidence.score).toBeCloseTo(0.52);
    expect(evidence.score).toBeGreaterThanOrEqual(evidence.band_low);
    expect(evidence.score).toBeLessThan(evidence.band_high);
    expect(evidence.pair_count).toBe(
      evidence.demo_count_a * evidence.demo_count_b,
    );
    // The reasons quote the statistics shown next to them.
    const spread = (evidence.score_p90 - evidence.score_p10).toFixed(3);
    expect(evidence.reasons[0]).toContain(`P90−P10=${spread}`);
  });

  it("scores the control voice clearly below the uncertainty band", async () => {
    for (const id of [ALPHA, BRAVO]) {
      const evidence = await voice.verifyPair(id, CHARLIE);
      expect(evidence.verdict).toBe("different");
      expect(evidence.score_max).toBeLessThan(evidence.band_low);
      expect(evidence.pair_count).toBe(
        evidence.demo_count_a * evidence.demo_count_b,
      );
    }
  });
});
