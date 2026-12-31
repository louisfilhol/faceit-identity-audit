// SPDX-License-Identifier: AGPL-3.0-only
/** Synthetic data for the read-only demo mode.
 *
 * Every value here is invented; no FACEIT account, SteamID, or real
 * investigation is referenced.
 *
 * The story: demo_alpha and demo_bravo share several friends, so their voices
 * are compared, and the result is inconclusive. demo_charlie is the control
 * account: no shared friend and a clearly different voice.
 *
 * Only `accounts`, `friendships`, `demoPlayers` and `voicePairs` are written
 * by hand. Everything else (events, snapshots, overlaps, counts, score
 * statistics) is derived from them, so the pages cannot contradict each other.
 */

import type {
  ClusterResponse,
  FriendsConfig,
  FriendsEvent,
  FriendsSnapshot,
  FriendsStatus,
  Health,
  MatchResponse,
  OverlapDetailResponse,
  OverlapListResponse,
  OverviewAccount,
  VerifyEvidence,
  VerifyVerdict,
  VoicePlayer,
} from "@/api/types";

// Dates are relative to "now" so the demo never shows stale data.
const now = Date.now();
const daysAgo = (d: number) => new Date(now - d * 86_400_000).toISOString();
const minutesAgo = (m: number) => (now - m * 60_000) / 1000;

export const demoHealth: Health = {
  status: "ok",
  friends_configured: true,
  voice_available: true,
};

// ---------------------------------------------------------------- friends

/** Watched accounts, and how many days ago each was first checked. */
const accounts = [
  { guid: "demo-guid-alpha", name: "demo_alpha", watchedFor: 28 },
  { guid: "demo-guid-bravo", name: "demo_bravo", watchedFor: 21 },
  { guid: "demo-guid-charlie", name: "demo_charlie", watchedFor: 14 },
];

/** Friend history in days ago. A friend already there on the first check has
 * `since` equal to the account's `watchedFor` and creates no event. */
const friendships: {
  account: string;
  friend: string;
  since: number;
  until?: number;
}[] = [
  { account: "demo_alpha", friend: "mika", since: 28 },
  { account: "demo_alpha", friend: "nori", since: 28 },
  { account: "demo_alpha", friend: "ivy", since: 28 },
  { account: "demo_alpha", friend: "oka", since: 28 },
  { account: "demo_alpha", friend: "pax", since: 12 },
  { account: "demo_alpha", friend: "rio", since: 3 },
  { account: "demo_bravo", friend: "mika", since: 21 },
  { account: "demo_bravo", friend: "zed", since: 21 },
  { account: "demo_bravo", friend: "kato", since: 21, until: 5 },
  { account: "demo_bravo", friend: "nori", since: 17 },
  { account: "demo_bravo", friend: "pax", since: 10 },
  { account: "demo_bravo", friend: "rio", since: 0.2 },
  { account: "demo_charlie", friend: "tess", since: 14 },
  { account: "demo_charlie", friend: "lumi", since: 14 },
  { account: "demo_charlie", friend: "odin", since: 14, until: 2 },
  { account: "demo_charlie", friend: "juno", since: 6 },
];

const friendId = (friend: string) => `demo-f-${friend}`;
const friendNick = (friend: string) => `demo_${friend}`;

export const demoEvents: { events: FriendsEvent[] } = {
  events: accounts
    .flatMap(({ name, watchedFor }) =>
      friendships
        .filter((f) => f.account === name)
        .flatMap((f) => [
          ...(f.since < watchedFor
            ? [{ day: f.since, kind: "added", account: name, friend: f.friend }]
            : []),
          ...(f.until !== undefined
            ? [
                {
                  day: f.until,
                  kind: "removed",
                  account: name,
                  friend: f.friend,
                },
              ]
            : []),
        ]),
    )
    .sort((a, b) => a.day - b.day)
    .map((e) => ({
      ts: daysAgo(e.day),
      account_lbl: e.account,
      kind: e.kind,
      friend_id: friendId(e.friend),
      nickname: friendNick(e.friend),
    })),
};

export const demoSnapshots: { snapshots: FriendsSnapshot[] } = {
  snapshots: accounts.flatMap(({ guid, name }) =>
    friendships
      .filter((f) => f.account === name && f.until === undefined)
      .map((f) => ({
        account_id: guid,
        friend_id: friendId(f.friend),
        nickname: friendNick(f.friend),
        first_seen: daysAgo(f.since),
        last_seen: daysAgo(0),
      })),
  ),
};

const friendsOf = (guid: string) =>
  demoSnapshots.snapshots.filter((s) => s.account_id === guid);

const overviewAccounts: OverviewAccount[] = accounts.map((a) => ({
  guid: a.guid,
  seeded_at: daysAgo(a.watchedFor),
  friend_count: friendsOf(a.guid).length,
  label: a.name,
}));

function commonFriends(guidA: string, guidB: string) {
  return friendsOf(guidA).flatMap((a) =>
    friendsOf(guidB)
      .filter((b) => b.friend_id === a.friend_id)
      .map((b) => ({
        friend_id: a.friend_id,
        nickname: a.nickname,
        first_seen_a: a.first_seen,
        first_seen_b: b.first_seen,
      })),
  );
}

export const demoOverlapList: OverlapListResponse = {
  accounts: overviewAccounts,
  pairs: overviewAccounts
    .flatMap((a, i) => overviewAccounts.slice(i + 1).map((b) => ({ a, b })))
    .map(({ a, b }) => {
      const common = commonFriends(a.guid, b.guid).length;
      return {
        guid_a: a.guid,
        guid_b: b.guid,
        friend_count_a: a.friend_count,
        friend_count_b: b.friend_count,
        common,
        jaccard: common / (a.friend_count + b.friend_count - common),
        label_a: a.label,
        label_b: b.label,
      };
    })
    .sort((p, q) => q.common - p.common),
};

/** Shared-friend detail for two watched accounts, or null when unknown. */
export function demoOverlapDetail(
  guidA: string,
  guidB: string,
): OverlapDetailResponse | null {
  const a = overviewAccounts.find((acc) => acc.guid === guidA);
  const b = overviewAccounts.find((acc) => acc.guid === guidB);
  if (!a || !b || a === b) return null;

  // Replay the history: who was on both friend lists after each change?
  const history = friendships.filter((f) =>
    [a.label, b.label].includes(f.account),
  );
  const friendsAt = (account: string | undefined, day: number) =>
    history
      .filter(
        (f) =>
          f.account === account &&
          f.since >= day &&
          (f.until === undefined || f.until < day),
      )
      .map((f) => f.friend);
  const bothWatched = Math.min(
    ...accounts
      .filter((acc) => [guidA, guidB].includes(acc.guid))
      .map((acc) => acc.watchedFor),
  );
  const days = new Set([
    bothWatched,
    ...history.flatMap((f) => [f.since, f.until ?? 0]),
    0,
  ]);

  const common = commonFriends(guidA, guidB);
  return {
    a,
    b,
    common_count: common.length,
    common_friends: common,
    timeline: [...days]
      .filter((day) => day <= bothWatched)
      .sort((x, y) => y - x)
      .map((day) => {
        const onB = friendsAt(b.label, day);
        return {
          ts: daysAgo(day),
          overlap: friendsAt(a.label, day).filter((f) => onB.includes(f))
            .length,
        };
      }),
    generated_at: daysAgo(0),
  };
}

export const demoConfig: FriendsConfig = {
  discord_webhook: "",
  discord_ping: "",
  accounts: accounts.map((a) => ({
    guid: a.guid,
    label: a.name,
    faceit: a.name,
  })),
  scheduler: { enabled: true, interval_minutes: 5 },
  _used_file: "config.json",
};

export const demoFriendsStatus: FriendsStatus = {
  used_file: "config.json",
  has_webhook: false,
  accounts: accounts.length,
  db_exists: true,
  event_count: demoEvents.events.length,
  snapshot_accounts: accounts.length,
  scheduler: {
    ...demoConfig.scheduler,
    configured: true,
    accounts: accounts.length,
    active: true,
    running: false,
    last_started: minutesAgo(3),
    last_finished: minutesAgo(2),
    last_result: {
      accounts: accounts.length,
      ok: accounts.length,
      failed: 0,
      added: 0,
      removed: 0,
    },
    last_error: null,
    next_run: minutesAgo(-3),
  },
};

// ---------------------------------------------------------------- voice

/** Voice profiles of the same three accounts. These SteamIDs are below the
 * first ID Steam ever assigned (76561197960265728), so nobody owns them. */
const alpha = "76561197960000001";
const bravo = "76561197960000002";
const charlie = "76561197960000003";

export const demoPlayers: VoicePlayer[] = [
  {
    steamid: alpha,
    nickname: "demo_alpha",
    consent: true,
    clip_count: 6,
    audio_sec: 95,
  },
  {
    steamid: bravo,
    nickname: "demo_bravo",
    consent: true,
    clip_count: 4,
    audio_sec: 71,
  },
  {
    steamid: charlie,
    nickname: "demo_charlie",
    consent: true,
    clip_count: 4,
    audio_sec: 64,
  },
];

const demoCounts: Record<string, number> = {
  [alpha]: 3,
  [bravo]: 2,
  [charlie]: 2,
};

// The backend's defaults: DEFAULT_THRESHOLD and VERDICT_MARGIN.
const THRESHOLD = 0.5;
const MARGIN = 0.05;

/** One similarity score per pair of recordings, as the backend compares them
 * (voice-identity-linker/core/linking.py). */
const voicePairs: {
  ids: [string, string];
  scores: number[];
  meanScore: number;
  verdict: VerifyVerdict;
  reasons: string[];
}[] = [
  {
    ids: [alpha, bravo],
    scores: [0.58, 0.47, 0.63, 0.5, 0.41, 0.54],
    meanScore: 0.53,
    verdict: "inconclusive",
    reasons: [
      "demo-pair scores vary widely (P90−P10=0.165)",
      "median score is inside the uncertainty band [0.450, 0.550)",
    ],
  },
  {
    ids: [alpha, charlie],
    scores: [0.13, 0.05, 0.16, 0.08, 0.19, 0.11],
    meanScore: 0.13,
    verdict: "different",
    reasons: ["repeated demo-pair scores agree outside the uncertainty band"],
  },
  {
    ids: [bravo, charlie],
    scores: [0.12, 0.2, 0.15, 0.07],
    meanScore: 0.14,
    verdict: "different",
    reasons: ["repeated demo-pair scores agree outside the uncertainty band"],
  },
];

/** Linear-interpolation percentile, like numpy's default. */
function percentile(values: number[], p: number): number {
  const sorted = [...values].sort((x, y) => x - y);
  const rank = (p / 100) * (sorted.length - 1);
  const low = sorted[Math.floor(rank)] ?? 0;
  const high = sorted[Math.ceil(rank)] ?? 0;
  return low + (high - low) * (rank % 1);
}

/** Voice evidence for two demo SteamIDs, or null when one is unknown. */
export function demoVerify(idA: string, idB: string): VerifyEvidence | null {
  const a = demoPlayers.find((p) => p.steamid === idA);
  const b = demoPlayers.find((p) => p.steamid === idB);
  const pair = voicePairs.find(
    ({ ids }) => idA !== idB && ids.includes(idA) && ids.includes(idB),
  );
  if (!a || !b || !pair) return null;

  const { scores, verdict } = pair;
  const median = percentile(scores, 50);
  const mean = scores.reduce((sum, s) => sum + s, 0) / scores.length;
  const sameFraction =
    scores.filter((s) => s >= THRESHOLD).length / scores.length;
  return {
    a: { steamid: a.steamid, nickname: a.nickname },
    b: { steamid: b.steamid, nickname: b.nickname },
    score: median,
    mean_score: pair.meanScore,
    threshold: THRESHOLD,
    same_speaker: verdict === "inconclusive" ? null : verdict === "same",
    verdict,
    band_low: THRESHOLD - MARGIN,
    band_high: THRESHOLD + MARGIN,
    clip_count_a: a.clip_count,
    clip_count_b: b.clip_count,
    demo_count_a: demoCounts[idA] ?? 0,
    demo_count_b: demoCounts[idB] ?? 0,
    pair_count: scores.length,
    window_pair_count: a.clip_count * b.clip_count,
    pair_scores: scores,
    score_min: Math.min(...scores),
    score_max: Math.max(...scores),
    score_mean: mean,
    score_std: Math.sqrt(
      scores.reduce((sum, s) => sum + (s - mean) ** 2, 0) / scores.length,
    ),
    score_p10: percentile(scores, 10),
    score_p90: percentile(scores, 90),
    agreement: Math.max(sameFraction, 1 - sameFraction),
    same_pair_fraction: sameFraction,
    evidence_quality: verdict === "inconclusive" ? "low" : "medium",
    reasons: pair.reasons,
  };
}

/** The other demo voices, closest first. */
export function demoMatch(steamid: string, k: number): MatchResponse {
  const matches = demoPlayers.flatMap((player) => {
    const evidence = demoVerify(steamid, player.steamid);
    if (!evidence) return [];
    return [
      {
        ...player,
        score: evidence.mean_score,
        verdict: evidence.verdict,
        median_score: evidence.score,
        agreement: evidence.agreement,
        same_pair_fraction: evidence.same_pair_fraction,
        evidence_quality: evidence.evidence_quality,
        reasons: evidence.reasons,
      },
    ];
  });
  matches.sort((x, y) => y.score - x.score);
  return { threshold: THRESHOLD, matches: matches.slice(0, k) };
}

export const demoCluster: ClusterResponse = {
  demo_id: 1,
  groups: [
    [
      { steamid: alpha, nickname: "demo_alpha" },
      { steamid: bravo, nickname: "demo_bravo" },
    ],
    [{ steamid: charlie, nickname: "demo_charlie" }],
  ],
};

/** What the Voice page opens on: the two accounts that share friends. */
export const demoLinkedVoices = [alpha, bravo] as const;
