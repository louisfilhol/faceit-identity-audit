// SPDX-License-Identifier: AGPL-3.0-only
import type { VoiceRef } from "@/api/types";
import { personBy } from "./story";
import { clipOf } from "./voices";

/** The clip of an invented player, a file of the site itself. */
export function demoClipUrl({ demo_id, steamid }: VoiceRef): string | null {
  const nickname = personBy("steamid", steamid)?.nickname;
  return nickname ? clipOf({ nickname, demo_id }) : null;
}
