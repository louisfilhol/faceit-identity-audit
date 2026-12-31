// SPDX-License-Identifier: AGPL-3.0-only
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fixtures, installFetchRoutes, renderApp } from "@/test/harness";

let restore: () => void;

beforeEach(() => {
  restore = installFetchRoutes(fixtures.defaultRoutes(true)).restore;
});

afterEach(() => {
  restore();
  sessionStorage.clear();
});

describe("voice module availability", () => {
  it("hides the unavailable banner and lists players when the module is ready", async () => {
    window.location.hash = "#/voice";
    renderApp();
    expect(
      await screen.findByRole("heading", { name: "Voice comparison" }),
    ).toBeTruthy();
    expect(await screen.findByText("PlayerOne")).toBeTruthy();
    expect(screen.queryByText(/Voice module unavailable/)).toBeNull();
    expect(screen.getByLabelText("Search players by nickname")).toBeTruthy();
  });

  it("shows the responsible-use banner and never fetches players when unavailable", async () => {
    const mock = installFetchRoutes(fixtures.defaultRoutes(false));
    restore = mock.restore;
    window.location.hash = "#/voice";
    renderApp();
    expect(
      await screen.findByText(/Voice comparison isn’t ready/),
    ).toBeTruthy();
    expect(screen.getByText(/Ask the workspace owner/)).toBeTruthy();
    // The players endpoint must stay untouched in this state.
    expect(
      mock.calls.find((c) => c.url === "/api/voice/players"),
    ).toBeUndefined();
    // Consent messaging stays visible.
    expect(screen.getByText(/never proof of identity/i)).toBeTruthy();
  });

  it("renders consent tags per player", async () => {
    window.location.hash = "#/voice";
    renderApp();
    expect(await screen.findByText("PlayerOne")).toBeTruthy();
    expect(screen.getByText("yes")).toBeTruthy();
  });
});

describe("voice comparison forms", () => {
  it("start empty in normal mode", async () => {
    window.location.hash = "#/voice";
    renderApp();
    expect(
      await screen.findByLabelText("First account Steam ID"),
    ).toHaveDisplayValue("");
    expect(screen.getByLabelText("Second account Steam ID")).toHaveValue("");
    expect(screen.getByLabelText("Account Steam ID")).toHaveValue("");
    expect(screen.queryByText("Evidence details")).toBeNull();
    expect(screen.queryByText(/Sample result/)).toBeNull();
  });
});

describe("voice page in demo mode", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/?demo=1#/voice");
  });

  it("opens on the two linked accounts with their result and reasons", async () => {
    renderApp();
    expect(
      await screen.findByLabelText("First account Steam ID"),
    ).toHaveDisplayValue("76561197960000001");
    expect(screen.getByLabelText("Second account Steam ID")).toHaveValue(
      "76561197960000002",
    );
    expect(screen.getByText("demo_alpha and demo_bravo")).toBeTruthy();
    expect(screen.getByText("similarity 0.520")).toBeTruthy();
    expect(screen.getByText("Not enough evidence")).toBeTruthy();
    expect(screen.getByText(/inside the uncertainty band/)).toBeVisible();
  });

  it("renders the result of Compare for the accounts entered", async () => {
    renderApp();
    const second = await screen.findByLabelText("Second account Steam ID");
    await userEvent.clear(second);
    await userEvent.type(second, "76561197960000003");
    await userEvent.click(screen.getByRole("button", { name: "Compare" }));
    expect(await screen.findByText("Likely different")).toBeTruthy();
    expect(screen.getByText("demo_alpha and demo_charlie")).toBeTruthy();
    expect(screen.getByText("similarity 0.120")).toBeTruthy();
  });

  it("renders the results of Find matches", async () => {
    renderApp();
    await userEvent.click(
      await screen.findByRole("button", { name: "Find matches" }),
    );
    expect(await screen.findByText("0.520 ?")).toBeTruthy();
    expect(screen.getByText("0.120 different")).toBeTruthy();
    // The page is still there: a bad payload used to unmount the whole app.
    expect(
      within(screen.getByRole("navigation", { name: "Primary" })).getByText(
        "Voice comparison",
      ),
    ).toBeTruthy();
  });
});
