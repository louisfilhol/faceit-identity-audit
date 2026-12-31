// SPDX-License-Identifier: AGPL-3.0-only
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as cases from "@/api/cases";
import * as settings from "@/api/settings";
import * as voice from "@/api/voice";
import { openApp, steamid } from "@/test/harness";
import { isDemoMode } from "./demoMode";
import {
  afterTheBan,
  banned,
  beforeTheBan,
  otherVoice,
  sameVoice,
} from "./story";
import { positionOf, scoreOf, verdictOf } from "./voices";

const click = async (role: "button" | "link" | "checkbox", name: string) =>
  userEvent.click(await screen.findByRole(role, { name }));

let fetchSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  window.history.replaceState(null, "", "/?demo=1");
  fetchSpy = vi.fn(async () => {
    throw new Error("Demo mode reached the network");
  });
  vi.stubGlobal("fetch", fetchSpy);
});

afterEach(() => {
  expect(
    fetchSpy.mock.calls.filter(([url]) => String(url).includes("/api")),
  ).toEqual([]);
});

describe("when demo mode is on", () => {
  it("needs ?demo=1 or a build made for it", () => {
    expect(isDemoMode()).toBe(true);
    window.history.replaceState(null, "", "/?demo=0");
    expect(isDemoMode()).toBe(false);
    vi.stubEnv("VITE_DEMO_ONLY", "1");
    expect(isDemoMode()).toBe(true);
  });

  it("always says that the players are invented", async () => {
    openApp("/settings");
    expect(await screen.findByText(/The players are invented/)).toBeVisible();
  });
});

describe("both journeys", () => {
  it("reaches an answer in one click, with the credit of the clips", async () => {
    openApp();
    await click("link", "Compare the two voices");
    expect(
      await screen.findByRole("heading", { name: "Very similar voices" }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Play kestrel" })).toBeVisible();
    expect(screen.getByRole("link", { name: "LibriSpeech" })).toBeVisible();
    expect(screen.getByRole("link", { name: "CC BY 4.0" })).toBeVisible();
  });

  it("starts a case and finds a suspect", async () => {
    openApp("/cases/new");
    await click("button", "Find player");
    const date = await screen.findByLabelText("When were they banned?");
    await userEvent.type(date, "2026-01-02");
    await click("button", "Choose which friends to watch");
    await click("checkbox", "corvid");
    await click("button", "Start watching");
    expect(
      await screen.findByRole(
        "heading",
        { name: "1 possible new account" },
        { timeout: 4000 },
      ),
    ).toBeVisible();
    await click("link", "Compare voices with fieldfare");
    expect(
      await screen.findByRole("heading", { name: "We need to hear fieldfare" }),
    ).toBeVisible();
  });
});

describe("the voices", () => {
  it("shows one real pair of each kind", () => {
    const same = scoreOf(banned.nickname, sameVoice.nickname);
    const different = scoreOf(otherVoice.nickname, banned.nickname);
    expect([same, different]).toEqual([0.827, 0.142]);
    expect([verdictOf(same), verdictOf(different)]).toEqual([
      "same",
      "different",
    ]);
  });

  it("places every score in the zone of its verdict", () => {
    for (let score = -0.2; score <= 1; score += 0.01) {
      const position = positionOf(score);
      expect(position).toBeGreaterThanOrEqual(0);
      expect(position).toBeLessThanOrEqual(1);
      const zone =
        position < 0.4 ? "different" : position < 0.6 ? "unclear" : "same";
      expect(zone).toBe(verdictOf(score));
    }
  });
});

describe("the answers", () => {
  // Through the real API functions: each must be answered without a server.
  it("covers every request the app can make", async () => {
    const [a, b] = [beforeTheBan, afterTheBan].map(({ demo, speakers }) => ({
      demo_id: demo.demo_id,
      steamid: speakers[0]!.steamid,
    })) as [
      Parameters<typeof voice.compareVoices>[0],
      { demo_id: number; steamid: string },
    ];
    const [first] = await cases.fetchCases();
    const id = first!.id;
    const [guid] = (await cases.fetchCase(id)).suspects.map((s) => s.guid);
    const answers = await Promise.all([
      voice.fetchDemos(),
      voice.fetchSpeakers(1),
      voice.compareVoices(a, b),
      voice.fetchClosest(a, 2),
      voice.fetchRemovedPlayers(),
      voice.removePlayer(steamid(1)),
      voice.allowPlayer(steamid(1)),
      cases.lookupPlayer("osprey"),
      cases.fetchFriendsOf(banned.guid),
      cases.updateCase(id, { since: first!.since }),
      cases.dismissSuspect(id, guid!, false),
      settings.fetchFriendsStatus(),
      settings.fetchFriendsConfig(),
      settings.saveSchedule({ enabled: true, interval_minutes: 5 }),
      settings.saveFriendsConfig({
        discord_webhook: "",
        discord_ping: "",
        accounts: [],
      }),
    ]);
    expect(answers.every(Boolean)).toBe(true);
  });

  it("adds the sample demo to the list once it is analysed", async () => {
    vi.useFakeTimers();
    const { job_id } = await voice.uploadDemo(new File([], "sample.dem"));
    expect((await voice.fetchIngestJob(job_id)).status).toBe("running");
    vi.advanceTimersByTime(20_000);
    const job = await voice.fetchIngestJob(job_id);
    vi.useRealTimers();
    expect(job.status).toBe("completed");
    const demos = await voice.fetchDemos();
    expect(demos.map((d) => d.demo_id)).toContain(job.result?.demo_id);
  });
});
