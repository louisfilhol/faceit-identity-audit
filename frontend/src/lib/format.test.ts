// SPDX-License-Identifier: AGPL-3.0-only
import {
  daysBetween,
  formatAgo,
  formatList,
  formatNames,
  formatSpan,
  formatTalkTime,
} from "./format";

it("writes talk time", () => {
  expect([3.2, 60, 95].map(formatTalkTime)).toEqual([
    "3 s",
    "1 min",
    "1 min 35 s",
  ]);
});

it("writes how long ago something happened", () => {
  const now = Date.parse("2026-12-31T12:00:00Z");
  const ago = (iso: string) => formatAgo(iso, now);
  expect(ago("2026-12-31T11:59:40Z")).toBe("just now");
  expect(ago("2026-12-31T11:55:00Z")).toBe("5 minutes ago");
  expect(ago("2026-12-30T12:00:00Z")).toBe("yesterday");
  expect(ago("2026-12-10T12:00:00Z")).toBe("3 weeks ago");
  expect(ago("2026-08-31T12:00:00Z")).toBe("4 months ago");
});

it("counts calendar days and writes them in the largest fitting unit", () => {
  expect(daysBetween("2026-12-01", "2026-12-03T23:00:00Z")).toBe(2);
  expect([1, 20, 90, 800].map(formatSpan)).toEqual([
    "1 day",
    "3 weeks",
    "3 months",
    "2 years",
  ]);
});

it("joins names", () => {
  expect(formatList(["a"])).toBe("a");
  expect(formatList(["a", "b", "c"])).toBe("a, b and c");
  expect(formatNames(["a", "b", "c", "d", "e"])).toBe("a, b, c and 2 more");
});
