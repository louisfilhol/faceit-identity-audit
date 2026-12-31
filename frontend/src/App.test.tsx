// SPDX-License-Identifier: AGPL-3.0-only
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { down, mockApi, openApp } from "@/test/harness";

const heading = (name: string) =>
  screen.findByRole("heading", { level: 1, name });

describe("addresses", () => {
  it.each([
    ["/", "Is it the same voice?"],
    ["/overview", "Is it the same voice?"],
    ["/voice", "Is it the same voice?"],
    ["/nowhere", "Is it the same voice?"],
    ["/friends", "Find a banned player’s new account"],
    ["/players", "Is it the same voice?"],
    ["/result", "Is it the same voice?"],
    ["/cases/new/friends", "Who got banned?"],
  ])("%s leads somewhere sensible", async (address, title) => {
    mockApi({});
    openApp(address);
    expect(await heading(title)).toBeInTheDocument();
  });
});

describe("moving around", () => {
  it("marks the current page and focuses the new heading", async () => {
    mockApi({});
    openApp();
    await userEvent.click(
      screen.getByRole("link", { name: "Find a banned player" }),
    );
    expect(await heading("Find a banned player’s new account")).toHaveFocus();
    expect(
      screen.getByRole("link", { name: "Find a banned player" }),
    ).toHaveAttribute("aria-current", "page");
    expect(document.title).toContain("Find a banned player");
  });

  it("skips to the content", async () => {
    mockApi({});
    openApp("/settings");
    await userEvent.click(
      screen.getByRole("button", { name: "Skip to content" }),
    );
    expect(screen.getByRole("main")).toHaveFocus();
  });
});

describe("when the server is not running", () => {
  it("says how to start it, then comes back by itself", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = mockApi({ "GET /api/health": down });
    openApp();
    expect(await heading("The app isn’t running")).toBeInTheDocument();
    expect(screen.getByText("./run.sh")).toBeInTheDocument();

    api.set("GET /api/health", { status: "ok", voice_available: true });
    await vi.advanceTimersByTimeAsync(4000);
    expect(await heading("Is it the same voice?")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("keeps the page when it stops later", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = mockApi({});
    openApp("/settings");
    await heading("Settings");
    await screen.findByText("Nobody has been removed.");

    api.set("GET /api/health", down);
    await vi.advanceTimersByTimeAsync(45_000);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The app has stopped answering.",
    );
    expect(await heading("Settings")).toBeInTheDocument();
    vi.useRealTimers();
  });
});
