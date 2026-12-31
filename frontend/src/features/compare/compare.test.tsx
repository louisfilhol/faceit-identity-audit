// SPDX-License-Identifier: AGPL-3.0-only
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  comparison,
  demos,
  down,
  mockApi,
  openApp,
  refuse,
  resultAddress,
  speakers1,
  steamid,
} from "@/test/harness";

const slot = (name: string) => screen.findByRole("region", { name });
const demoFile = (name: string) => new File(["demo"], name);
const upload = async (name: string, file: File) =>
  userEvent.upload(within(await slot(name)).getByLabelText(/Drag/), file, {
    applyAccept: false,
  });

const job = (changes: object) => ({
  job_id: "j1",
  status: "running",
  result: null,
  error: null,
  progress: {
    phase: "embedding",
    current: 0,
    total: 0,
    percent: 0,
    players: [],
  },
  ...changes,
});

describe("comparing two players, from the first screen to the answer", () => {
  it("picks stored demos, then players, then shows the answer", async () => {
    const api = mockApi({});
    openApp();
    await userEvent.click(
      within(await slot("Demo 1")).getByRole("button", { name: /mirage/ }),
    );
    expect(
      screen.getByText("Add the other demo to choose the players."),
    ).toBeVisible();
    await userEvent.click(
      within(await slot("Demo 2")).getByRole("button", { name: /inferno/ }),
    );
    await userEvent.click(
      screen.getByRole("link", { name: "Choose the players" }),
    );

    await userEvent.click(await screen.findByRole("radio", { name: /alpha/ }));
    expect(screen.getByText("Now pick a player in demo 2.")).toBeVisible();
    await userEvent.click(screen.getByRole("radio", { name: /bravo/ }));
    const main = screen.getByRole("main");
    await userEvent.click(
      within(main).getByRole("link", { name: "Compare voices" }),
    );

    expect(
      await screen.findByRole("heading", { name: "Very similar voices" }),
    ).toHaveFocus();
    expect(window.location.hash).toBe(`#${resultAddress}`);
    expect(api.sent("POST /api/voice/compare")).toEqual([
      {
        a: { demo_id: 1, steamid: steamid(1) },
        b: { demo_id: 2, steamid: steamid(2) },
      },
    ]);
  });

  it("changes one player and keeps the other", async () => {
    mockApi({});
    openApp(resultAddress);
    await userEvent.click(
      await screen.findByRole("link", { name: "Change the players" }),
    );
    expect(await screen.findByRole("radio", { name: /alpha/ })).toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: /zed/ }));
    expect(window.location.hash).toContain(`player1=${steamid(1)}`);
    expect(window.location.hash).toContain(`player2=${steamid(5)}`);
  });
});

describe("adding demos", () => {
  it("shows the progress of one while the other fails", async () => {
    mockApi({
      "POST /api/voice/ingest": { job_id: "j1" },
      "GET /api/voice/ingest/j1": job({
        progress: {
          phase: "embedding",
          current: 2,
          total: 9,
          percent: 30,
          players: [{ nickname: "mika", status: "running" }],
        },
      }),
    });
    openApp();
    await upload("Demo 1", demoFile("mirage.dem"));
    await upload("Demo 2", demoFile("holiday.jpg"));

    expect(
      within(await slot("Demo 2")).getByText(/This isn’t a CS2 demo/),
    ).toBeVisible();
    const first = within(await slot("Demo 1"));
    expect(
      await first.findByText("Listening to mika, player 3 of 9"),
    ).toBeVisible();
    expect(first.getByRole("progressbar")).toHaveValue(30);
  });

  it("fills the drop zone once the analysis is over", async () => {
    const api = mockApi({
      "POST /api/voice/ingest": { job_id: "j1" },
      "GET /api/voice/ingest/j1": job({ status: "queued" }),
    });
    openApp();
    await upload("Demo 1", demoFile("ancient.dem.zst"));
    const first = within(await slot("Demo 1"));
    expect(await first.findByText(/Waiting its turn/)).toBeVisible();

    api.set("GET /api/voice/demos", [
      { ...demos[0], demo_id: 3, name: "ancient.dem.zst" },
      ...demos,
    ]);
    api.set(
      "GET /api/voice/ingest/j1",
      job({ status: "completed", result: { demo_id: 3 } }),
    );
    expect(
      await first.findByRole(
        "button",
        { name: "Change demo 1" },
        { timeout: 3000 },
      ),
    ).toBeVisible();
    expect(first.getByText("ancient.dem.zst")).toBeVisible();
    expect(window.location.hash).toBe("#/?demo1=3");
  });

  it("goes on watching an analysis after a reload", async () => {
    mockApi({
      "POST /api/voice/ingest": { job_id: "j1" },
      "GET /api/voice/ingest/j1": job({}),
    });
    const { unmount } = openApp();
    await upload("Demo 1", demoFile("mirage.dem"));
    await screen.findByText("Looking for voices…");
    unmount();
    openApp();
    expect(await screen.findByText("Looking for voices…")).toBeVisible();
  });

  it.each([
    [
      "the server refuses the file",
      { "POST /api/voice/ingest": refuse(507, "The disk is full.") },
      "The disk is full.",
    ],
    [
      "the analysis fails",
      {
        "POST /api/voice/ingest": { job_id: "j1" },
        "GET /api/voice/ingest/j1": job({
          status: "failed",
          error: "This demo is damaged.",
        }),
      },
      "This demo is damaged.",
    ],
    [
      "the app was restarted meanwhile",
      {
        "POST /api/voice/ingest": { job_id: "j1" },
        "GET /api/voice/ingest/j1": refuse(404, "ingest job not found"),
      },
      /The app was restarted/,
    ],
  ])("explains itself when %s", async (_case, routes, message) => {
    mockApi(routes);
    openApp();
    await upload("Demo 1", demoFile("mirage.dem"));
    const first = within(await slot("Demo 1"));
    expect(await first.findByRole("alert")).toHaveTextContent(message);
    // Another file can be tried right away.
    expect(first.getByLabelText(/Drag/)).toBeInTheDocument();
  });
});

describe("the first screen without demos", () => {
  it("only asks for files when nothing is stored", async () => {
    mockApi({ "GET /api/voice/demos": [] });
    openApp();
    await slot("Demo 1");
    expect(screen.queryByText(/one you already added/)).toBeNull();
  });

  it("offers to try again when the demos can't be loaded", async () => {
    const api = mockApi({
      "GET /api/voice/demos": refuse(500, "The database is locked."),
    });
    openApp();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The database is locked.",
    );
    api.set("GET /api/voice/demos", demos);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await slot("Demo 1")).toBeVisible();
  });

  it("says where to get a demo", async () => {
    const { unmount } = openWith([]);
    expect(await screen.findByText(/download the demo/)).toBeVisible();
    unmount();
    openWith(demos);
    const summary = await screen.findByText("Where to get a demo");
    expect(screen.getByText(/download the demo/)).not.toBeVisible();
    await userEvent.click(summary);
    expect(screen.getByText(/download the demo/)).toBeVisible();
  });

  function openWith(stored: typeof demos) {
    mockApi({ "GET /api/voice/demos": stored });
    return openApp();
  }
});

describe("when demos can't be analysed on this computer", () => {
  const problem =
    "The app isn't fully installed. Run ./setup.sh again, then restart it.";
  const broken = {
    "GET /api/health": {
      status: "ok",
      voice_available: true,
      voice_problem: problem,
    },
  };

  it("says so before a file is chosen, and keeps stored demos usable", async () => {
    mockApi(broken);
    openApp();
    const first = within(await slot("Demo 1"));
    expect(await screen.findByRole("alert")).toHaveTextContent(problem);
    expect(screen.queryByLabelText(/Drag/)).toBeNull();
    await userEvent.click(first.getByRole("button", { name: /mirage/ }));
    expect(
      await first.findByRole("button", { name: "Change demo 1" }),
    ).toBeVisible();
  });

  it("doesn't offer another demo below an answer", async () => {
    mockApi(broken);
    openApp(resultAddress);
    expect(await screen.findByRole("alert")).toHaveTextContent(problem);
    expect(
      screen.queryByRole("button", { name: "Add another demo" }),
    ).toBeNull();
  });

  it("shows one message when the voice part is missing altogether", async () => {
    mockApi({
      "GET /api/health": { status: "ok", voice_available: false },
      "GET /api/voice/demos": refuse(500, "voice module unavailable"),
    });
    openApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("./setup.sh");
    expect(await screen.findAllByRole("alert")).toHaveLength(1);
  });
});

describe("choosing the players", () => {
  const address = "/players?demo1=1&demo2=2";

  it("shows who talks too little, but doesn't let them be picked", async () => {
    mockApi({});
    openApp(address);
    const oka = await screen.findByRole("radio", { name: /oka/ });
    expect(oka).toBeDisabled();
    expect(oka).toHaveAccessibleName(/Talks too little \(2 s\)/);
    expect(screen.getByRole("radio", { name: /alpha/ })).toHaveAccessibleName(
      /1 min 35 s/,
    );
  });

  it("sorts the other demo by likeness", async () => {
    const api = mockApi({
      "POST /api/voice/closest": {
        results: [
          { steamid: steamid(2), verdict: "same" },
          { steamid: steamid(5), verdict: "different" },
        ],
      },
    });
    openApp(address);
    await userEvent.click(await screen.findByRole("radio", { name: /mika/ }));
    await userEvent.click(
      screen.getByRole("button", {
        name: "Not sure who? Show the voices closest to mika",
      }),
    );
    const second = within(screen.getByRole("group", { name: /Demo 2/ }));
    expect(
      await second.findByRole("radio", { name: /bravo.*Very similar/ }),
    ).toBeVisible();
    expect(
      second.getAllByRole("radio").map((radio) => radio.getAttribute("value")),
    ).toEqual([steamid(2), steamid(5), steamid(6)]);
    expect(api.sent("POST /api/voice/closest")).toEqual([
      { demo_id: 1, steamid: steamid(3), other_demo_id: 2 },
    ]);
  });

  it("doesn't compare a player with the same recording", async () => {
    mockApi({});
    openApp("/players?demo1=1&demo2=1");
    const [first, second] = await screen.findAllByRole("radio", {
      name: /alpha/,
    });
    await userEvent.click(first as HTMLElement);
    await userEvent.click(second as HTMLElement);
    expect(screen.getByText(/the same player in the same demo/)).toBeVisible();
  });

  it("explains a demo in which nobody talks", async () => {
    mockApi({
      "GET /api/voice/demos/1/speakers": { ...speakers1, speakers: [] },
    });
    openApp(address);
    expect(await screen.findByText(/Nobody talks in this demo/)).toBeVisible();
  });
});

describe("the answer", () => {
  it.each([
    ["same", "low", "Similar voices", "This could be the same person."],
    [
      "same",
      "high",
      "Very similar voices",
      "This is very likely the same person.",
    ],
    [
      "different",
      "medium",
      "Different voices",
      "These are probably two different people.",
    ],
    ["unclear", "low", "We can’t tell", /not alike enough/],
  ] as const)("%s, %s confidence", async (verdict, confidence, title, text) => {
    const position = { same: 0.8, different: 0.1, unclear: 0.5 }[verdict];
    mockApi({
      "POST /api/voice/compare": comparison({ verdict, confidence, position }),
    });
    openApp(resultAddress);
    expect(
      await screen.findByRole("heading", { level: 1, name: title }),
    ).toBeVisible();
    expect(screen.getByText(text)).toBeVisible();
    const zone = {
      same: "Same voice",
      different: "Different voices",
      unclear: "Can’t tell",
    }[verdict];
    expect(screen.getByRole("main")).toHaveTextContent(
      `${zone} (the result is here)`,
    );
  });

  it.each(["same", "different", "unclear"] as const)(
    "never presents %s as proof",
    async (verdict) => {
      mockApi({ "POST /api/voice/compare": comparison({ verdict }) });
      openApp(resultAddress);
      expect(
        await screen.findByText(/not proof|isn’t proof|Don’t conclude/),
      ).toBeVisible();
    },
  );

  it("says what would make it more certain", async () => {
    const { a, b } = comparison();
    mockApi({
      "POST /api/voice/compare": comparison({
        a: { ...a, recordings: 3 },
        b: { ...b, speech_sec: 9 },
        warnings: [
          "single_recording",
          "short_speech",
          "same_match",
          "recordings_disagree",
        ],
      }),
    });
    openApp(resultAddress);
    const text = await screen.findByText(/This is based on/);
    expect(text).toHaveTextContent("3 demos of alpha and 1 demo of bravo");
    expect(text).toHaveTextContent("Another demo where bravo talks");
    expect(text).toHaveTextContent("bravo only talks for 9 s");
    expect(text).toHaveTextContent("come from the same match");
    expect(text).toHaveTextContent("don’t all point the same way");
  });

  it("words one account in two demos differently", async () => {
    const { a } = comparison();
    mockApi({
      "POST /api/voice/compare": comparison({
        b: { ...a, demo_id: 2 },
        verdict: "different",
        position: 0.2,
        warnings: ["same_account", "single_recording"],
      }),
    });
    openApp(resultAddress);
    expect(
      await screen.findByText(/Someone else may have been playing on it/),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Add another demo" }),
    ).toBeNull();
  });

  it("keeps the numbers behind Details", async () => {
    mockApi({});
    openApp(resultAddress);
    const details = await screen.findByText("Details");
    const score = screen.getByText("from 0.40");
    expect(score).not.toBeVisible();
    await userEvent.click(details);
    expect(score).toBeVisible();
  });

  it("plays one clip at a time", async () => {
    const play = vi
      .spyOn(HTMLMediaElement.prototype, "play")
      .mockImplementation(function (this: HTMLMediaElement) {
        this.dispatchEvent(new Event("play"));
        return Promise.resolve();
      });
    const pause = vi
      .spyOn(HTMLMediaElement.prototype, "pause")
      .mockImplementation(function (this: HTMLMediaElement) {
        this.dispatchEvent(new Event("pause"));
      });
    const { a, b } = comparison();
    mockApi({
      "POST /api/voice/compare": comparison({
        a: { ...a, has_clip: true },
        b: { ...b, has_clip: true },
      }),
    });
    openApp(resultAddress);
    await userEvent.click(
      await screen.findByRole("button", { name: "Play alpha" }),
    );
    expect(play.mock.contexts[0]).toHaveAttribute(
      "src",
      `/api/voice/clips/1/${steamid(1)}`,
    );
    await userEvent.click(screen.getByRole("button", { name: "Play bravo" }));
    expect(screen.getByRole("button", { name: "Play alpha" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Pause bravo" }));
    expect(screen.getByRole("button", { name: "Play bravo" })).toBeVisible();
    play.mockRestore();
    pause.mockRestore();
  });

  it("uses one more demo once it is analysed", async () => {
    const api = mockApi({
      "POST /api/voice/ingest": { job_id: "j1" },
      "GET /api/voice/ingest/j1": job({
        status: "completed",
        result: { demo_id: 1 },
      }),
    });
    openApp(resultAddress);
    await userEvent.click(
      await screen.findByRole("button", { name: "Add another demo" }),
    );
    const { a } = comparison();
    api.set(
      "POST /api/voice/compare",
      comparison({
        a: { ...a, recordings: 2 },
        confidence: "high",
        warnings: [],
      }),
    );
    await upload("Another demo of alpha or bravo", demoFile("mirage.dem"));
    expect(
      await screen.findByText(/mirage.dem was added, with the voice of alpha/),
    ).toBeVisible();
    expect(
      await screen.findByText("This is very likely the same person."),
    ).toBeVisible();
  });

  it("doesn't claim that a demo it already had changed the answer", async () => {
    const api = mockApi({
      "POST /api/voice/ingest": { job_id: "j1" },
      "GET /api/voice/ingest/j1": job({
        status: "completed",
        result: { demo_id: 1 },
      }),
    });
    openApp(resultAddress);
    await userEvent.click(
      await screen.findByRole("button", { name: "Add another demo" }),
    );
    await upload("Another demo of alpha or bravo", demoFile("mirage.dem"));
    expect(
      await screen.findByText("mirage.dem was already part of this answer."),
    ).toBeVisible();
    expect(api.sent("POST /api/voice/compare").length).toBeGreaterThan(1);
  });

  it("shows why two voices can't be compared, and a way out", async () => {
    mockApi({
      "POST /api/voice/compare": refuse(
        403,
        "This player asked not to be analysed, so nothing is stored.",
      ),
    });
    openApp(resultAddress);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "asked not to be analysed",
    );
    expect(
      screen.getByRole("link", { name: "Choose other players" }),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("says so when the server goes away", async () => {
    mockApi({ "POST /api/voice/compare": down });
    openApp(resultAddress);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The app is not answering.",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  });
});
