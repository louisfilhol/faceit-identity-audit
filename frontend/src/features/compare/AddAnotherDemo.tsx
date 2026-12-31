// SPDX-License-Identifier: AGPL-3.0-only
import { useState } from "react";
import { Loading } from "@/components/Loading";
import type { Comparison } from "@/api/types";
import { useHealth } from "@/layout/useHealth";
import { VoiceProblem } from "@/layout/VoiceProblem";
import { formatList } from "@/lib/format";
import { DemoSlot } from "./DemoSlot";
import { nameOf } from "./playerName";
import { useSpeakers } from "./queries";
import { useUploads } from "./uploadsContext";

/** Adds one more demo of either player. The comparison uses every stored demo
 * of both, so the answer above updates by itself. */
export function AddAnotherDemo({
  comparison,
  updating,
}: {
  comparison: Comparison;
  updating: boolean;
}) {
  const { a, b } = comparison;
  const slot = `more-${a.steamid}-${b.steamid}`;
  const { uploads } = useUploads();
  const [open, setOpen] = useState(slot in uploads);
  /** The demo just added, and how many demos counted before it. */
  const [last, setLast] = useState<{ demoId: number; counted: number }>();
  const added = useSpeakers(last?.demoId);
  const { voiceProblem } = useHealth();
  const counted = a.recordings + b.recordings;

  // Comparing an account with itself only looks at the two chosen demos.
  if (comparison.warnings.includes("same_account")) return null;

  const heard = [a, b].filter((voice) =>
    added.data?.speakers.some((s) => s.steamid === voice.steamid && s.usable),
  );

  const outcome = () => {
    const name = added.data?.name;
    if (heard.length === 0) {
      return `${name} was added, but neither player talks enough in it. The answer has not changed.`;
    }
    // Only claim what the answer on screen shows.
    return counted > (last?.counted ?? 0)
      ? `${name} was added, with the voice of ${formatList(heard.map(nameOf))}. The answer above now uses it.`
      : `${name} was already part of this answer.`;
  };

  return (
    <div className="more-demos">
      {last && (updating || added.isPending) ? (
        <Loading>Comparing again with the new demo…</Loading>
      ) : added.data ? (
        <p role="status">{outcome()}</p>
      ) : null}
      <VoiceProblem />
      {voiceProblem ? null : open ? (
        <DemoSlot
          slot={slot}
          title={`Another demo of ${nameOf(a)} or ${nameOf(b)}`}
          tone="plain"
          onChange={(demoId) => {
            if (demoId !== undefined) setLast({ demoId, counted });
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
