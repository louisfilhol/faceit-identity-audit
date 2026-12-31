// SPDX-License-Identifier: AGPL-3.0-only
import type { ReactNode } from "react";

/** A message that says what happened and what to do about it. */
export function Notice({
  title,
  tone = "info",
  children,
  action,
}: {
  title: string;
  tone?: "info" | "problem";
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div
      className={`notice ${tone}`}
      role={tone === "problem" ? "alert" : undefined}
    >
      <p className="notice-title">{title}</p>
      {children ? <div className="notice-body">{children}</div> : null}
      {action ? <div className="actions">{action}</div> : null}
    </div>
  );
}
