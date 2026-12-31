// SPDX-License-Identifier: AGPL-3.0-only
import type { Verdict } from "@/api/types";

const ZONES: { verdict: Verdict; label: string }[] = [
  { verdict: "different", label: "Different voices" },
  { verdict: "unclear", label: "Can’t tell" },
  { verdict: "same", label: "Same voice" },
];

/** Where the result falls between "different" and "same". The columns are as
 * wide as the zones of `position`: 0 to 0.4, 0.4 to 0.6, 0.6 to 1. */
export function VoiceScale({
  verdict,
  position,
}: {
  verdict: Verdict;
  position: number;
}) {
  return (
    <div className="scale">
      <div className="scale-track">
        {ZONES.map((zone) => (
          <span
            key={zone.verdict}
            className={zone.verdict === verdict ? "zone here" : "zone"}
          />
        ))}
        <span
          className="scale-marker"
          style={{ left: `${Math.min(Math.max(position, 0), 1) * 100}%` }}
        />
      </div>
      <div className="scale-labels">
        {ZONES.map((zone) => (
          <span
            key={zone.verdict}
            className={zone.verdict === verdict ? "here" : ""}
          >
            {zone.label}
            {zone.verdict === verdict ? (
              <span className="visually-hidden"> (the result is here)</span>
            ) : null}
          </span>
        ))}
      </div>
    </div>
  );
}
