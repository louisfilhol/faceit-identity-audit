// SPDX-License-Identifier: AGPL-3.0-only
import type { ReactNode } from "react";
import { Notice } from "./Notice";

/** Shown in place of something that could not be loaded. */
export function LoadError({
  title,
  error,
  onRetry,
  children,
}: {
  title: string;
  error: Error;
  onRetry?: () => void;
  /** Another way out, next to "Try again". */
  children?: ReactNode;
}) {
  return (
    <Notice
      tone="problem"
      title={title}
      action={
        <>
          {onRetry ? (
            <button type="button" className="button" onClick={onRetry}>
              Try again
            </button>
          ) : null}
          {children}
        </>
      }
    >
      <p>{error.message}</p>
    </Notice>
  );
}
