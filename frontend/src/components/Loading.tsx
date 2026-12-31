// SPDX-License-Identifier: AGPL-3.0-only
import type { ReactNode } from "react";

export function Loading({ children }: { children: ReactNode }) {
  return (
    <p className="loading" role="status">
      <span className="loading-bars" aria-hidden="true">
        <i />
        <i />
        <i />
        <i />
      </span>
      {children}
    </p>
  );
}
