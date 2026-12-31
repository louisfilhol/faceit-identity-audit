// SPDX-License-Identifier: AGPL-3.0-only

/** The idea of the page in one picture. The same is written next to it. */
export function HowItWorks() {
  return (
    <svg
      className="how-it-works"
      viewBox="0 0 640 210"
      role="img"
      aria-label="The banned account and the new account share the same friends."
    >
      <g className="links banned">
        <path d="M118 84 298 36M124 84H298M118 84 298 132" />
      </g>
      <g className="links new">
        <path d="M342 36 522 84M342 84H516M342 132 522 84" />
      </g>
      <circle className="blue" cx="96" cy="84" r="34" />
      <path className="cross" d="M83 71l26 26M109 71 83 97" />
      <circle className="friend" cx="320" cy="36" r="22" />
      <circle className="friend" cx="320" cy="84" r="22" />
      <circle className="friend" cx="320" cy="132" r="22" />
      <circle className="gold" cx="544" cy="84" r="34" />
      <text className="mark" x="544" y="97">
        ?
      </text>
      <text x="96" y="194">
        Banned
      </text>
      <text x="320" y="194">
        Their friends
      </text>
      <text x="544" y="194">
        New account
      </text>
    </svg>
  );
}
