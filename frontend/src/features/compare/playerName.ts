// SPDX-License-Identifier: AGPL-3.0-only

/** Some players in a demo have no known nickname. */
export function nameOf(player: {
  nickname: string | null;
  steamid: string;
}): string {
  return player.nickname ?? `Unnamed player ${player.steamid.slice(-4)}`;
}
