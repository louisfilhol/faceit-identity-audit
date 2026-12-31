// SPDX-License-Identifier: AGPL-3.0-only
import { Notice } from "@/components/Notice";
import { useHealth } from "./useHealth";

/** Why demos can't be added, before the user tries. Nothing when they can. */
export function VoiceProblem({ children }: { children?: string }) {
  const { voiceProblem } = useHealth();
  if (!voiceProblem) return null;
  return (
    <Notice tone="problem" title="You can’t add demos yet">
      <p>{voiceProblem}</p>
      {children ? <p>{children}</p> : null}
    </Notice>
  );
}
