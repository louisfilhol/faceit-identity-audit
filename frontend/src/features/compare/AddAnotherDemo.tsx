// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import type { Comparison } from "@/api/types";
import { formatList } from "@/lib/format";
import { DemoSlot } from "./DemoSlot";
import { nameOf } from "./playerName";
import { useSpeakers } from "./queries";
import { useUploads } from "./uploadsContext";

/** Adds one more demo of either player. The comparison uses every stored demo
 * of both, so the answer above updates by itself. */
export function AddAnotherDemo({ comparison }: { comparison: Comparison }) {
  const { a, b } = comparison;
  const slot = `more-${a.steamid}-${b.steamid}`;
  const { uploads } = useUploads();
  const [open, setOpen] = useState(slot in uploads);
  const [addedDemoId, setAddedDemoId] = useState<number>();
  const added = useSpeakers(addedDemoId);

  // Comparing an account with itself only looks at the two chosen demos.
  if (comparison.warnings.includes("same_account")) return null;

  const heard = [a, b].filter((voice) =>
    added.data?.speakers.some((s) => s.steamid === voice.steamid && s.usable),
  );

  return (
    <div className="more-demos">
      {added.data ? (
        <p role="status">
          {heard.length > 0
            ? `${added.data.name} was added, with the voice of ${formatList(heard.map(nameOf))}. The answer above now uses it.`
            : `${added.data.name} was added, but neither player talks enough in it. The answer has not changed.`}
        </p>
      ) : null}
      {open ? (
        <DemoSlot
          slot={slot}
          title={`Another demo of ${nameOf(a)} or ${nameOf(b)}`}
          tone="plain"
          onChange={(demoId) => {
            setAddedDemoId(demoId);
            setOpen(false);
          }}
        />
      ) : (
        <button type="button" className="button" onClick={() => setOpen(true)}>
          Add another demo
        </button>
      )}
    </div>
  );
}
