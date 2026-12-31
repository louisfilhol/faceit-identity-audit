// SPDX-License-Identifier: AGPL-3.0-only
/** Wording of dates, durations and counts. */

const DAY_MS = 86_400_000;

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** "2026-12-01" or a full timestamp → "1 December 2026". */
export function formatDay(iso: string): string {
  return dayFormat.format(new Date(iso));
}

/** Today as YYYY-MM-DD, the format of a date field. */
export function today(): string {
  return new Date().toISOString().slice(0, 10);
}

/** 95 → "1 min 35 s". */
export function formatTalkTime(seconds: number): string {
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  if (minutes === 0) return `${rest} s`;
  return rest === 0 ? `${minutes} min` : `${minutes} min ${rest} s`;
}

/** "just now", "5 minutes ago", "yesterday", "3 weeks ago". */
export function formatAgo(iso: string, now = Date.now()): string {
  const minutes = Math.round((new Date(iso).getTime() - now) / 60_000);
  if (minutes > -1) return "just now";
  if (minutes > -60) return relative.format(minutes, "minute");
  const hours = Math.round(minutes / 60);
  if (hours > -24) return relative.format(hours, "hour");
  const days = Math.round(hours / 24);
  if (days > -14) return relative.format(days, "day");
  if (days > -60) return relative.format(Math.round(days / 7), "week");
  return relative.format(Math.round(days / 30), "month");
}

/** Whole calendar days from one date to another, in UTC. */
export function daysBetween(from: string, to: string): number {
  const day = (iso: string) => Math.floor(new Date(iso).getTime() / DAY_MS);
  return day(to) - day(from);
}

/** 800 days → "2 years", 45 → "6 weeks", 3 → "3 days". */
export function formatSpan(days: number): string {
  if (days >= 730) return `${Math.floor(days / 365)} years`;
  if (days >= 60) return `${Math.round(days / 30)} months`;
  if (days >= 14) return `${Math.round(days / 7)} weeks`;
  return plural(days, "day");
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** ["a", "b", "c"] → "a, b and c". */
export function formatList(items: string[]): string {
  if (items.length < 2) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

const NAMES_SHOWN = 4;

/** Like `formatList`, but a long list ends with "and 12 more". */
export function formatNames(names: string[]): string {
  if (names.length <= NAMES_SHOWN) return formatList(names);
  const shown = names.slice(0, NAMES_SHOWN - 1);
  return formatList([...shown, `${names.length - shown.length} more`]);
}
