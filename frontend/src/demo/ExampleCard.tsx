// SPDX-License-Identifier: AGPL-3.0-only
import { Link } from "react-router";
import { resultPath } from "@/features/compare/selection";
import {
  afterTheBan,
  banned,
  beforeTheBan,
  otherVoice,
  sameVoice,
  type Person,
} from "./story";

const example = (other: Person) =>
  resultPath({
    demo1: beforeTheBan.demo.demo_id,
    player1: banned.steamid,
    demo2: afterTheBan.demo.demo_id,
    player2: other.steamid,
  });

/** One click from the first screen of the demo to an answer. */
export function ExampleCard() {
  return (
    <section className="example" aria-label="Example">
      <p>
        <b className="blue">{banned.nickname}</b> got banned. A few days later,
        the same friends add <b className="gold">{sameVoice.nickname}</b>. Is it
        the same person?
      </p>
      <div className="actions">
        <Link className="button primary" to={example(sameVoice)}>
          Compare the two voices
        </Link>
        <Link className="text-button" to={example(otherVoice)}>
          Or see two different voices
        </Link>
      </div>
    </section>
  );
}
