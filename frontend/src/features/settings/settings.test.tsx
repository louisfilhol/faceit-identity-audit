// SPDX-License-Identifier: AGPL-3.0-only
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockApi, openApp, refuse, steamid } from "@/test/harness";

const click = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));

describe("automatic checks", () => {
  it("turns them on at once", async () => {
    const api = mockApi({ "PUT /api/friends/scheduler": { ok: true } });
    openApp("/settings");
    await userEvent.click(await screen.findByRole("switch"));
    expect(await screen.findByText(/^Saved\./)).toBeVisible();
    expect(api.sent("PUT /api/friends/scheduler")).toEqual([
      { enabled: true, interval_minutes: 5 },
    ]);
  });

  it("goes back and says why when saving fails", async () => {
    mockApi({
      "PUT /api/friends/scheduler": refuse(400, "There is nothing to check."),
    });
    openApp("/settings");
    const toggle = await screen.findByRole("switch");
    await userEvent.click(toggle);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "There is nothing to check.",
    );
    expect(toggle).not.toBeChecked();
  });
});

describe("Discord alerts", () => {
  const webhook = "https://discord.com/api/webhooks/123/abc";

  it("saves the link and leaves the rest of the file alone", async () => {
    const api = mockApi({ "PUT /api/friends/config": { ok: true } });
    openApp("/settings");
    const field = await screen.findByLabelText("Discord webhook link");
    await userEvent.type(field, "https://example.com");
    await click("Save");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "This isn’t a Discord webhook link.",
    );
    await userEvent.clear(field);
    await userEvent.type(field, webhook);
    await click("Save");
    expect(await screen.findByText("Saved. Alerts are on.")).toBeVisible();
    expect(api.sent("PUT /api/friends/config")).toEqual([
      {
        discord_webhook: webhook,
        discord_ping: "",
        accounts: [{ guid: "kept", label: "Kept" }],
        note: "typed by hand",
      },
    ]);
  });

  it("doesn't take the example file for the user's", async () => {
    const api = mockApi({
      "GET /api/friends/config": {
        discord_webhook:
          "https://discord.com/api/webhooks/PASTE_YOUR_WEBHOOK_HERE",
        discord_ping: "",
        accounts: [{ faceit: "MyFaceitName" }],
        _used_file: "config.example.json",
      },
      "PUT /api/friends/config": { ok: true },
    });
    openApp("/settings");
    expect(await screen.findByLabelText("Discord webhook link")).toHaveValue(
      "",
    );
    await click("Save");
    await screen.findByText("Saved. Alerts are off.");
    expect(api.sent("PUT /api/friends/config")).toMatchObject([
      { accounts: [] },
    ]);
  });
});

describe("removing a player from voice analysis", () => {
  const field = () =>
    screen.findByLabelText("FACEIT nickname, profile link or SteamID");

  it("asks first, then deletes, and can allow them again", async () => {
    const removed = [
      { steamid: steamid(1), opted_out_at: "2026-12-20T10:00:00Z" },
    ];
    const api = mockApi({
      [`PUT /api/voice/opt-outs/${steamid(1)}`]: {},
      [`DELETE /api/voice/opt-outs/${steamid(1)}`]: {},
    });
    openApp("/settings");
    await userEvent.type(await field(), "banned_guy{Enter}");
    expect(await screen.findByText(/This can’t be undone/)).toBeVisible();
    api.set("GET /api/voice/opt-outs", removed);
    await click("Remove banned_guy");
    expect(await screen.findByText("banned_guy was removed.")).toBeVisible();
    expect(
      await screen.findByText("Removed on 20 December 2026"),
    ).toBeVisible();

    expect(
      screen.getByText(/Only their SteamID and the date are kept, on purpose/),
    ).toBeVisible();

    api.set("GET /api/voice/opt-outs", []);
    await click(`Allow again ${steamid(1)}`);
    expect(await screen.findByText("Nobody has been removed.")).toBeVisible();
  });

  it("takes a SteamID or a Steam profile link without a search", async () => {
    const api = mockApi({});
    openApp("/settings");
    await userEvent.type(
      await field(),
      `https://steamcommunity.com/profiles/${steamid(3)}{Enter}`,
    );
    expect(
      await screen.findByRole("button", { name: `Remove ${steamid(3)}` }),
    ).toBeVisible();
    expect(api.calls.some((c) => c.route.includes("lookup"))).toBe(false);
  });

  it("asks for the SteamID when FACEIT doesn't give it", async () => {
    mockApi({
      "GET /api/friends/lookup": {
        guid: "g",
        nickname: "ghost",
        steamid: null,
      },
    });
    openApp("/settings");
    await userEvent.type(await field(), "ghost{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Type their SteamID instead",
    );
  });
});
