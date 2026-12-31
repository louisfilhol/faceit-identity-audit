// SPDX-License-Identifier: AGPL-3.0-only
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import App from "@/App";
import type {
  BanCase,
  Comparison,
  Demo,
  DemoSpeakers,
  Speaker,
  Suspect,
} from "@/api/types";

/** An answer: a body for 200, `refuse()`, `down`, or a function of the request
 * body that gives one of those. */
type Answer = unknown | ((body: unknown) => unknown);

class Refusal {
  constructor(
    readonly status: number,
    readonly body: unknown,
  ) {}
}

/** An error, with the sentence the server sends along. */
export const refuse = (status: number, detail: unknown) =>
  new Refusal(status, { detail });

/** The server does not answer at all. */
export const down = Symbol("down");

export interface Call {
  route: string;
  body: unknown;
}

/** Answers "METHOD /path" routes. Anything else is refused with a 404. */
export function mockApi(routes: Record<string, Answer>) {
  const calls: Call[] = [];
  const all: Record<string, Answer> = { ...defaultRoutes, ...routes };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const route = `${init?.method ?? "GET"} ${input}`;
      const body =
        typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
      calls.push({ route, body });
      let answer = all[route] ?? all[route.split("?")[0] ?? ""];
      if (typeof answer === "function") answer = answer(body);
      if (answer === down) throw new TypeError("Failed to fetch");
      if (answer === undefined) answer = refuse(404, `No route ${route}`);
      return answer instanceof Refusal
        ? new Response(JSON.stringify(answer.body), { status: answer.status })
        : new Response(JSON.stringify(answer), { status: 200 });
    }),
  );
  return {
    calls,
    sent: (route: string) =>
      calls.filter((call) => call.route === route).map((call) => call.body),
    set: (route: string, answer: Answer) => {
      all[route] = answer;
    },
  };
}

/** Opens the app at an address, as if it had been typed. */
export function openApp(address = "/") {
  window.location.hash = `#${address}`;
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>,
  );
}

export const steamid = (n: number) => `7656119800000000${n}`;

const speaker = (
  n: number,
  nickname: string | null,
  speech_sec: number,
): Speaker => ({
  steamid: steamid(n),
  nickname,
  speech_sec,
  usable: speech_sec >= 5,
  has_clip: false,
});

export const demos: Demo[] = [
  {
    demo_id: 2,
    name: "inferno.dem",
    created_at: "2026-12-20T10:00:00Z",
    speaker_count: 3,
  },
  {
    demo_id: 1,
    name: "mirage.dem",
    created_at: "2026-12-10T10:00:00Z",
    speaker_count: 3,
  },
];

export const speakers1: DemoSpeakers = {
  demo_id: 1,
  name: "mirage.dem",
  speakers: [
    speaker(1, "alpha", 95),
    speaker(3, "mika", 48),
    speaker(4, "oka", 2),
  ],
};

export const speakers2: DemoSpeakers = {
  demo_id: 2,
  name: "inferno.dem",
  speakers: [
    speaker(5, "zed", 80),
    speaker(2, "bravo", 71),
    speaker(6, "rio", 3),
  ],
};

export const resultAddress = `/result?demo1=1&player1=${steamid(1)}&demo2=2&player2=${steamid(2)}`;

export function comparison(changes: Partial<Comparison> = {}): Comparison {
  return {
    a: {
      ...speaker(1, "alpha", 95),
      demo_id: 1,
      demo_name: "mirage.dem",
      recordings: 1,
    },
    b: {
      ...speaker(2, "bravo", 71),
      demo_id: 2,
      demo_name: "inferno.dem",
      recordings: 1,
    },
    verdict: "same",
    confidence: "medium",
    position: 0.82,
    score: 0.71,
    warnings: ["single_recording"],
    details: {
      pair_scores: [0.71],
      agreement: 1,
      compared_speech_sec: 71,
      different_below: 0.25,
      same_from: 0.4,
      preprocessing: ["silero"],
    },
    ...changes,
  };
}

const account = (guid: string) => ({
  guid,
  nickname: guid,
  avatar: null,
});

export function suspect(changes: Partial<Suspect> = {}): Suspect {
  return {
    ...account("new_guy"),
    steamid: steamid(2),
    account_created_at: "2026-12-03T18:00:00Z",
    created_after_ban: true,
    added_by: [
      {
        guid: "mika",
        nickname: "mika",
        seen_at: "2026-12-05T10:00:00Z",
        was_there_at_first_check: false,
      },
      {
        guid: "nori",
        nickname: "nori",
        seen_at: "2026-12-06T10:00:00Z",
        was_there_at_first_check: false,
      },
    ],
    added_by_count: 2,
    dismissed: false,
    ...changes,
  };
}

export function banCase(changes: Partial<BanCase> = {}): BanCase {
  return {
    id: 7,
    banned: { ...account("banned_guy"), steamid: steamid(1) },
    since: "2026-12-01",
    last_checked: new Date().toISOString(),
    watched: ["mika", "nori", "pax"].map((guid) => ({
      ...account(guid),
      friend_count: 40,
      last_checked: new Date().toISOString(),
      error: null,
    })),
    suspects: [suspect()],
    ...changes,
  };
}

const defaultRoutes: Record<string, Answer> = {
  "GET /api/health": {
    status: "ok",
    friends_configured: true,
    voice_available: true,
  },
  "GET /api/voice/demos": demos,
  "GET /api/voice/demos/1/speakers": speakers1,
  "GET /api/voice/demos/2/speakers": speakers2,
  "POST /api/voice/compare": comparison(),
  "GET /api/voice/opt-outs": [],
  "GET /api/friends/cases": [],
  "GET /api/friends/status": {
    has_webhook: false,
    scheduler: {
      enabled: false,
      interval_minutes: 5,
      running: false,
      last_error: null,
    },
  },
  "GET /api/friends/config": {
    discord_webhook: "",
    discord_ping: "",
    accounts: [{ guid: "kept", label: "Kept" }],
    note: "typed by hand",
    _used_file: "config.json",
  },
  "GET /api/friends/lookup": {
    ...account("banned_guy"),
    country: "fr",
    steamid: steamid(1),
    created_at: "2021-04-03T00:00:00Z",
  },
  "GET /api/friends/lookup/banned_guy/friends": {
    friends: ["mika", "nori", "pax"].map(account),
  },
};
