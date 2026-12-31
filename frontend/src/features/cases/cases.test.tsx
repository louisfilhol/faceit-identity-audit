// SPDX-License-Identifier: AGPL-3.0-only
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  banCase,
  comparison,
  down,
  mockApi,
  openApp,
  refuse,
  steamid,
  suspect,
} from "@/test/harness";

const press = async (role: "button" | "link" | "checkbox", name: string) =>
  userEvent.click(await screen.findByRole(role, { name }));
const title = (name: string) =>
  screen.findByRole("heading", { level: 1, name });
const caseRoute = "GET /api/friends/cases/7";
const friendsAddress = "/cases/new/friends?player=banned_guy&since=2026-12-01";

describe("starting a case", () => {
  it("goes from the banned player to the suspects", async () => {
    const unchecked = banCase({ last_checked: null, suspects: [] });
    const api = mockApi({
      "POST /api/friends/cases": unchecked,
      [caseRoute]: unchecked,
      "POST /api/friends/cases/7/check": banCase(),
    });
    openApp("/cases");
    expect(
      await screen.findByText(/often come back on a new account/),
    ).toBeVisible();

    await userEvent.type(
      await screen.findByLabelText(/Their FACEIT nickname/),
      "banned_guy{Enter}",
    );
    expect(
      await screen.findByText("On FACEIT since 3 April 2021"),
    ).toBeVisible();
    await press("button", "Choose which friends to watch");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Choose the day of the ban.",
    );
    fireEvent.change(screen.getByLabelText("When were they banned?"), {
      target: { value: "2026-12-01" },
    });
    await press("button", "Choose which friends to watch");

    await title("Which friends do you want to watch?");
    expect(await screen.findByText(/Any ten will do/)).toBeVisible();
    await press("button", "Start watching");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Pick at least one person",
    );
    await press("checkbox", "mika");
    await press("checkbox", "pax");
    await press("button", "Start watching");

    expect(await title("1 account to check")).toBeVisible();
    expect(api.sent("POST /api/friends/cases")).toEqual([
      {
        banned_guid: "banned_guy",
        since: "2026-12-01",
        watched_guids: ["mika", "pax"],
      },
    ]);
    // A new case is checked once, without being asked.
    expect(api.sent("POST /api/friends/cases/7/check")).toHaveLength(1);
  });

  it("comes back to the first step with what was typed", async () => {
    mockApi({});
    openApp(friendsAddress);
    await press("link", "Change the banned player");
    expect(await screen.findByLabelText(/Their FACEIT nickname/)).toHaveValue(
      "banned_guy",
    );
    await press("button", "Find player");
    expect(await screen.findByLabelText("When were they banned?")).toHaveValue(
      "2026-12-01",
    );
  });

  it("explains that capital letters matter when nobody is found", async () => {
    mockApi({ "GET /api/friends/lookup": refuse(404, "nope") });
    openApp("/cases/new");
    await userEvent.type(
      await screen.findByLabelText(/Their FACEIT nickname/),
      "Banned_Guy",
    );
    await press("button", "Find player");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No FACEIT player is called “Banned_Guy”. Capital letters matter",
    );
  });

  it("lets people be added by nickname when the list can't be read", async () => {
    const api = mockApi({
      "GET /api/friends/lookup/banned_guy/friends": refuse(
        404,
        "FACEIT has no public friend list for this account.",
      ),
      "POST /api/friends/cases": refuse(502, "FACEIT did not answer."),
    });
    openApp(friendsAddress);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "FACEIT has no public friend list for this account.",
    );
    api.set("GET /api/friends/lookup", {
      guid: "zed",
      nickname: "zed",
      avatar: null,
    });
    const field = screen.getByLabelText(/^Add someone by nickname/);
    await userEvent.type(field, "zed{Enter}");
    expect(await screen.findByRole("checkbox", { name: "zed" })).toBeChecked();

    await press("button", "Start watching");
    expect(await screen.findByText("FACEIT did not answer.")).toBeVisible();
    expect(api.sent("POST /api/friends/cases")).toMatchObject([
      { watched_guids: ["zed"] },
    ]);
  });

  it("filters a long list and stops at 30 people", async () => {
    const friends = Array.from({ length: 300 }, (_, i) => ({
      guid: `g${i}`,
      nickname: `player${String(i).padStart(3, "0")}`,
      avatar: null,
    }));
    mockApi({ "GET /api/friends/lookup/banned_guy/friends": { friends } });
    openApp(friendsAddress);
    const filter = await screen.findByLabelText(
      "Find someone among 300 friends",
    );
    await userEvent.type(filter, "PLAYER299");
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    await press("checkbox", "player299");
    await userEvent.clear(filter);

    const boxes = screen.getAllByRole("checkbox");
    expect(screen.queryByText(/of 30 people/)).toBeNull();
    for (const box of boxes.slice(0, 24)) fireEvent.click(box);
    expect(screen.getByRole("status")).toHaveTextContent(
      "25 of 30 people at most",
    );
    for (const box of boxes.slice(24, 29)) fireEvent.click(box);
    expect(screen.getByRole("status")).toHaveTextContent(
      "30 people, the most for one case",
    );
    expect(boxes[40]).toBeDisabled();
  });
});

describe("the list of cases", () => {
  it("shows every case and what was found", async () => {
    const { id, banned, since } = banCase();
    mockApi({
      "GET /api/friends/cases": [
        {
          id,
          banned,
          since,
          watched_count: 3,
          suspect_count: 2,
          last_checked: "2026-12-10T00:00:00Z",
        },
        {
          id: 8,
          banned: { ...banned, nickname: null },
          since,
          watched_count: 1,
          suspect_count: 0,
          last_checked: null,
        },
      ],
    });
    openApp("/cases");
    expect(
      await screen.findByRole("link", {
        name: /banned_guy.*2 accounts to check/,
      }),
    ).toHaveAttribute("href", "#/cases/7");
    expect(
      screen.getByRole("link", { name: /Unnamed player.*Not checked yet/ }),
    ).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Start a new case" }),
    ).toBeVisible();
  });
});

describe("a case", () => {
  it("says why someone is a suspect", async () => {
    mockApi({ [caseRoute]: banCase() });
    openApp("/cases/7");
    expect(
      await screen.findByText(
        "Added since the ban by 2 of the 3 people you watch (mika and nori). Account created 2 days after the ban.",
      ),
    ).toBeVisible();
  });

  it("sets a suspect aside and takes it back", async () => {
    const dismissed = banCase({ suspects: [suspect({ dismissed: true })] });
    const api = mockApi({
      [caseRoute]: banCase(),
      "PUT /api/friends/cases/7/suspects/new_guy": (body: unknown) =>
        (body as { dismissed: boolean }).dismissed ? dismissed : banCase(),
    });
    openApp("/cases/7");
    await press("button", "Not them: new_guy");
    expect(await title("No account to check yet")).toBeVisible();
    expect(screen.getByText("Not them (1)")).toBeVisible();
    await press("button", "Undo");
    expect(await title("1 account to check")).toBeVisible();
    expect(api.sent("PUT /api/friends/cases/7/suspects/new_guy")).toEqual([
      { dismissed: true },
      { dismissed: false },
    ]);
  });

  it("says what happens next without suspects, and offers to go on", async () => {
    const api = mockApi({
      [caseRoute]: banCase({ suspects: [] }),
      "PUT /api/friends/scheduler": { ok: true },
    });
    openApp("/cases/7");
    expect(await title("No account to check yet")).toBeVisible();
    expect(screen.getByText(/it will show up here/)).toBeVisible();
    await press("button", "Check automatically");
    expect(api.sent("PUT /api/friends/scheduler")).toEqual([
      { enabled: true, interval_minutes: 5 },
    ]);
  });

  it("shows that a check failed and whose list can't be read", async () => {
    const [first, ...others] = banCase().watched;
    mockApi({
      [caseRoute]: banCase({
        watched: [
          { ...first!, friend_count: null, error: "The list is private." },
          ...others,
        ],
      }),
      "POST /api/friends/cases/7/check": refuse(
        409,
        "A check is already running. Try again in a few minutes.",
      ),
    });
    openApp("/cases/7");
    expect(await screen.findByText(/The list is private\./)).toBeVisible();
    await press("button", "Check now");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A check is already running.",
    );
  });

  it("doesn't claim there are no suspects when nothing could be read", async () => {
    const unread = banCase({ last_checked: null, suspects: [] });
    mockApi({
      [caseRoute]: unread,
      "POST /api/friends/cases/7/check": unread,
    });
    openApp("/cases/7");
    expect(await title("Nothing could be read yet")).toBeVisible();
  });

  it("changes who is watched", async () => {
    const api = mockApi({
      [caseRoute]: banCase(),
      "PATCH /api/friends/cases/7": banCase(),
    });
    openApp("/cases/7");
    await press("link", "Change who you watch");
    await press("checkbox", "nori");
    await press("button", "Save");
    await title("1 account to check");
    expect(api.sent("PATCH /api/friends/cases/7")).toEqual([
      { watched_guids: ["mika", "pax"] },
    ]);
  });

  it("asks before deleting", async () => {
    const api = mockApi({
      [caseRoute]: banCase(),
      "DELETE /api/friends/cases/7": null,
    });
    openApp("/cases/7");
    await userEvent.click(await screen.findByText(/or delete this case/));
    await press("button", "Delete this case");
    expect(api.sent("DELETE /api/friends/cases/7")).toHaveLength(0);
    await press("button", "Yes, delete this case");
    expect(await title("Find a banned player’s new account")).toBeVisible();
  });

  it.each([
    ["it was deleted", refuse(404, "Gone."), "This case no longer exists"],
    ["the server is away", down, "This case could not be loaded"],
  ])("explains itself when %s", async (_case, answer, message) => {
    mockApi({ [caseRoute]: answer });
    openApp("/cases/7");
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });
});

describe("comparing voices from a case", () => {
  it("opens the answer when both players were heard", async () => {
    mockApi({
      [caseRoute]: banCase(),
      "POST /api/voice/compare": comparison(),
    });
    openApp("/cases/7");
    await press("link", "Compare voices with new_guy");
    expect(await title("Very similar voices")).toBeVisible();
    expect(window.location.hash).toContain("case=7");
    const [back] = screen.getAllByRole("link", { name: "Back to the case" });
    expect(back).toHaveAttribute("href", "#/cases/7");
  });

  it("says which recording is needed otherwise", async () => {
    mockApi({
      [caseRoute]: banCase({ suspects: [suspect({ steamid: steamid(9) })] }),
    });
    openApp("/cases/7/voice/new_guy");
    expect(await title("We need to hear new_guy")).toBeVisible();
    expect(
      screen.getByRole("region", { name: "A demo where new_guy talks" }),
    ).toBeVisible();
    expect(
      within(screen.getByRole("region", { name: "banned_guy" })).getByText(
        /We have this voice/,
      ),
    ).toBeVisible();
  });

  it("explains a recording that is too short", async () => {
    mockApi({
      [caseRoute]: banCase({ suspects: [suspect({ steamid: steamid(6) })] }),
    });
    openApp("/cases/7/voice/new_guy");
    expect(await screen.findByText(/only talks for 3 s/)).toBeVisible();
  });

  it("leaves the choice to the user without a Steam account", async () => {
    mockApi({
      [caseRoute]: banCase({ suspects: [suspect({ steamid: null })] }),
    });
    openApp("/cases/7/voice/new_guy");
    expect(
      await screen.findByRole("link", { name: "pick the players yourself" }),
    ).toHaveAttribute("href", "#/");
  });
});
