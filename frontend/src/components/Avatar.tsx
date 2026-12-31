// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import type { Account } from "@/api/types";

/** Profile picture, or the first letter of the nickname. Decorative: the
 * nickname is always written next to it. */
export function Avatar({
  account,
  size = "normal",
}: {
  account: Pick<Account, "nickname" | "avatar">;
  size?: "normal" | "large";
}) {
  const [failed, setFailed] = useState(false);
  return (
    <span className={`avatar ${size}`} aria-hidden="true">
      {account.avatar && !failed ? (
        <img
          src={account.avatar}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
        />
      ) : (
        (account.nickname.match(/[\p{L}\p{N}]/u)?.[0] ?? "?").toUpperCase()
      )}
    </span>
  );
}
