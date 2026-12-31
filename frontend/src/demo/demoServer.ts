// SPDX-License-Identifier: AGPL-3.0-only
/** Answers every API request in demo mode, from invented data in memory.
 *
 * Changes are really applied, so that both journeys can be completed, and are
 * forgotten when the page is closed.
 */

import type {
  CheckSchedule,
  ComparedVoice,
  Comparison,
  IngestJob,
  NewCase,
  RemovedPlayer,
  Speaker,
  VoiceRef,
} from "@/api/types";
import {
  checkCase,
  createCase,
  deleteCase,
  findCase,
  listCases,
  updateCase,
} from "./demoCases";
import {
  afterTheBan,
  banned,
  beforeTheBan,
  daysAgo,
  friendsOfOsprey,
  person,
  sampleDemo,
} from "./story";
import { confidenceOf, limits, positionOf, scoreOf, verdictOf } from "./voices";

const json = (body: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(body), { status });
const refuse = (status: number, detail: string) => json({ detail }, status);
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Long enough to see that something is happening. */
const CHECK_MS = 2500;
const SECONDS_PER_VOICE = 1.4;

const stored = [afterTheBan, beforeTheBan];
const removed: RemovedPlayer[] = [];
const jobs = new Map<string, number>();
let schedule: CheckSchedule = { enabled: false, interval_minutes: 5 };
let discord = { discord_webhook: "", discord_ping: "" };

const isRemoved = (steamid: string) =>
  removed.some((player) => player.steamid === steamid);

/** Also knows the sample demo before it is added, for reloaded addresses. */
function findDemo(id: number) {
  const found = [...stored, sampleDemo].find((d) => d.demo.demo_id === id);
  return (
    found && {
      demo: found.demo,
      speakers: found.speakers.filter((s) => !isRemoved(s.steamid)),
    }
  );
}

function findVoice({ demo_id, steamid }: VoiceRef): ComparedVoice | undefined {
  const found = findDemo(demo_id);
  const speaker = found?.speakers.find((s) => s.steamid === steamid);
  if (!found || !speaker?.usable) return undefined;
  return {
    demo_id,
    demo_name: found.demo.name,
    ...speaker,
    recordings:
      stored.filter((d) =>
        d.speakers.some((s) => s.steamid === steamid && s.usable),
      ).length || 1,
  };
}

const nameOf = (speaker: Pick<Speaker, "nickname">) => speaker.nickname ?? "";

function compare({ a, b }: { a: VoiceRef; b: VoiceRef }): Response {
  const [voiceA, voiceB] = [findVoice(a), findVoice(b)];
  if (!voiceA || !voiceB) {
    return refuse(404, "One of these players is not in this demo any more.");
  }
  const score = scoreOf(nameOf(voiceA), nameOf(voiceB));
  const answer: Comparison = {
    a: voiceA,
    b: voiceB,
    verdict: verdictOf(score),
    confidence: confidenceOf(score),
    position: positionOf(score),
    score,
    warnings: [
      ...(voiceA.recordings === 1 || voiceB.recordings === 1
        ? (["single_recording"] as const)
        : []),
      ...(a.demo_id === b.demo_id ? (["same_match"] as const) : []),
      ...(a.steamid === b.steamid ? (["same_account"] as const) : []),
    ],
    details: {
      pair_scores: [score],
      agreement: 1,
      compared_speech_sec: Math.min(voiceA.speech_sec, voiceB.speech_sec),
      ...limits,
      preprocessing: ["silence removed"],
    },
  };
  return json(answer);
}

function closest(body: VoiceRef & { other_demo_id: number }): Response {
  const voice = findVoice(body);
  const other = findDemo(body.other_demo_id);
  if (!voice || !other) return refuse(404, "This demo does not exist.");
  const results = other.speakers
    .filter((s) => s.usable && s.steamid !== body.steamid)
    .map((s) => {
      const score = scoreOf(nameOf(voice), nameOf(s));
      return {
        ...s,
        verdict: verdictOf(score),
        position: positionOf(score),
        score,
      };
    })
    .sort((x, y) => y.score - x.score);
  return json({ results });
}

/** An analysis that moves on with the clock. */
function ingestJob(jobId: string): Response {
  const started = jobs.get(jobId);
  if (started === undefined) return refuse(404, "This analysis is not known.");
  const voices = sampleDemo.speakers;
  const elapsed = (Date.now() - started) / 1000 - SECONDS_PER_VOICE;
  const current = Math.max(0, Math.floor(elapsed / SECONDS_PER_VOICE));
  const done = current >= voices.length;
  if (done && !stored.includes(sampleDemo)) stored.unshift(sampleDemo);
  const answer: IngestJob = {
    job_id: jobId,
    status: done ? "completed" : "running",
    result: done ? { demo_id: sampleDemo.demo.demo_id } : null,
    error: null,
    progress: {
      phase: elapsed < 0 ? "extracting" : "embedding",
      current,
      total: voices.length,
      percent: elapsed < 0 ? 5 : 10 + (90 * current) / voices.length,
      players: voices.map(({ nickname }, i) => ({
        nickname,
        status: i === current ? "running" : "queued",
      })),
    },
  };
  return json(answer);
}

function lookup(q: string): Response {
  const text = q.trim().split("/").at(-1) ?? "";
  const known = [
    banned,
    person("osprey"),
    ...friendsOfOsprey,
    person("nightjar"),
    person("mothwing"),
    person("paperkite"),
  ];
  const found = known.find((p) => p.nickname === text || p.guid === text);
  if (!found) return refuse(404, `No player found for '${q}'.`);
  return json({
    ...found,
    avatar: null,
    country: null,
    created_at: daysAgo(1500),
  });
}

async function answerVoice(
  path: string,
  method: string,
  body: unknown,
): Promise<Response | null> {
  if (path === "demos")
    return json(stored.map((d) => findDemo(d.demo.demo_id)?.demo));
  const demoId = path.match(/^demos\/(\d+)\/speakers$/)?.[1];
  if (demoId) {
    const found = findDemo(Number(demoId));
    if (!found) return refuse(404, "This demo does not exist.");
    return json({
      demo_id: found.demo.demo_id,
      name: found.demo.name,
      speakers: found.speakers,
    });
  }
  if (path === "compare") return compare(body as { a: VoiceRef; b: VoiceRef });
  if (path === "closest") {
    return closest(body as VoiceRef & { other_demo_id: number });
  }
  if (path === "ingest") {
    const job_id = `demo-${jobs.size + 1}`;
    jobs.set(job_id, Date.now());
    return json({ job_id }, 202);
  }
  const jobId = path.match(/^ingest\/(.+)$/)?.[1];
  if (jobId) return ingestJob(jobId);
  if (path === "opt-outs") return json(removed);
  const steamid = path.match(/^opt-outs\/(\d+)$/)?.[1];
  if (steamid && method === "PUT") {
    if (!isRemoved(steamid)) {
      removed.push({ steamid, opted_out_at: daysAgo(0) });
    }
    return json({ steamid });
  }
  if (steamid && method === "DELETE") {
    const index = removed.findIndex((player) => player.steamid === steamid);
    if (index >= 0) removed.splice(index, 1);
    return json({ steamid });
  }
  return null;
}

async function answerFriends(
  path: string,
  method: string,
  query: URLSearchParams,
  body: unknown,
): Promise<Response | null> {
  if (path === "lookup") return lookup(query.get("q") ?? "");
  const friendsOf = path.match(/^lookup\/([^/]+)\/friends$/)?.[1];
  if (friendsOf) {
    const friends = friendsOfOsprey.filter((p) => p.guid !== friendsOf);
    return json({
      friends: friends.map(({ guid, nickname }) => ({
        guid,
        nickname,
        avatar: null,
      })),
    });
  }
  if (path === "status") {
    return json({
      has_webhook: discord.discord_webhook !== "",
      scheduler: { ...schedule, running: false, last_error: null },
    });
  }
  if (path === "scheduler") {
    schedule = body as CheckSchedule;
    return json({ ok: true });
  }
  if (path === "config") {
    if (method === "PUT") discord = body as typeof discord;
    return json({ ...discord, accounts: [], _used_file: "config.json" });
  }
  if (path === "cases") {
    if (method === "GET") return json(listCases());
    const created = createCase(body as NewCase);
    return created
      ? json(created)
      : refuse(404, "This player does not exist in the demo.");
  }

  const [, id, action, guid] =
    path.match(/^cases\/(\d+)(?:\/([a-z]+)(?:\/(.+))?)?$/) ?? [];
  if (!id) return null;
  const item = findCase(Number(id));
  if (!item) return refuse(404, "This case does not exist.");
  if (action === "check") {
    await wait(CHECK_MS);
    return json(checkCase(item));
  }
  if (action === "suspects") {
    const suspect = item.suspects.find((s) => s.guid === guid);
    if (!suspect) return refuse(404, "This player is not a suspect.");
    suspect.dismissed = (body as { dismissed: boolean }).dismissed;
    return json(item);
  }
  if (method === "PATCH") {
    return json(updateCase(item, body as Partial<NewCase>));
  }
  if (method === "DELETE") {
    deleteCase(item);
    return json(null, 204);
  }
  return json(item);
}

/** The answer to a request, or null for one the demo does not know. */
export async function demoResponse(
  address: string,
  method: string,
  body?: unknown,
): Promise<Response | null> {
  const [path = "", query] = address.split("?");
  if (path === "/api/health") {
    return json({
      status: "ok",
      friends_configured: true,
      voice_available: true,
    });
  }
  const [, area, rest] = path.match(/^\/api\/(voice|friends)\/(.+)$/) ?? [];
  if (!rest) return null;
  return area === "voice"
    ? answerVoice(rest, method, body)
    : answerFriends(rest, method, new URLSearchParams(query), body);
}
