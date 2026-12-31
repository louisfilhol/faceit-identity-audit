// SPDX-License-Identifier: AGPL-3.0-only

/** 5 → "every 5 minutes", 60 → "every hour", 1440 → "once a day". */
export function formatInterval(minutes: number): string {
  if (minutes === 1) return "every minute";
  if (minutes === 1440) return "once a day";
  if (minutes === 60) return "every hour";
  if (minutes % 60 === 0) return `every ${minutes / 60} hours`;
  return `every ${minutes} minutes`;
}
