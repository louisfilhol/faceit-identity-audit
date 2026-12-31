// SPDX-License-Identifier: AGPL-3.0-only
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigationType } from "react-router";

const APP_NAME = "FACEIT Identity Audit";

/**
 * The main heading of a screen. It names the browser tab, and takes the focus
 * when the user moves from one screen to the next, so that screen readers
 * announce the new screen and Tab starts from its top.
 */
export function PageHeading({
  title,
  size = "normal",
  children,
}: {
  /** Name of the browser tab. */
  title: string;
  size?: "normal" | "answer";
  children: ReactNode;
}) {
  const ref = useRef<HTMLHeadingElement>(null);
  const navigation = useNavigationType();
  // Decided once: later changes of the address on the same screen, such as
  // picking a player, must not move the focus. "POP" is the first load or the
  // back button, where the browser restores the position itself.
  const [arrived] = useState(navigation !== "POP");

  useEffect(() => {
    document.title = `${title} · ${APP_NAME}`;
  }, [title]);

  useEffect(() => {
    if (!arrived) return;
    window.scrollTo(0, 0);
    ref.current?.focus({ preventScroll: true });
  }, [arrived]);

  return (
    <h1 ref={ref} tabIndex={-1} className={size === "answer" ? "answer" : ""}>
      {children}
    </h1>
  );
}
