# SPDX-License-Identifier: AGPL-3.0-only
"""Do two players, chosen in two demos, have the same voice?

Unlike linking.is_same_person, which demands several demos per player, this can
answer from a single recording each and says how much to trust the answer. The
limits behind the verdict are in decision_limits.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core import decision_limits, embedder, store
from core.decision_limits import Limits
from core.models import Speaker


class UnknownSpeakerError(LookupError):
    """The demo does not exist, or this player did not talk in it."""


class CannotCompareError(ValueError):
    """The players are known, but comparing them makes no sense."""


@dataclass(frozen=True)
class SpeakerRef:
    """The user's choice: this player, in this demo."""

    demo_id: int
    steamid: str


@dataclass(frozen=True)
class Comparison:
    a: Speaker
    b: Speaker
    recordings_a: int
    recordings_b: int
    verdict: str  # same, different or unclear
    confidence: str  # low, medium or high
    position: float  # 0 to 1 on screen, see scale_position
    score: float  # median of pair_scores
    warnings: list[str]
    pair_scores: list[float]  # one per pair of demos
    agreement: float  # share of pairs on the same side as most of them
    compared_speech_sec: float
    limits: Limits
    preprocessing: list[str]


def compare_players(a: SpeakerRef, b: SpeakerRef) -> Comparison:
    """Compare every stored recording of two players.

    Two recordings of one account are compared with each other only: using all
    its recordings would compare the account with itself.
    """
    store.require_not_opted_out(a.steamid, b.steamid)
    speaker_a, speaker_b = _usable_speaker(a), _usable_speaker(b)
    recordings_a = store.recordings_of(a.steamid)
    recordings_b = store.recordings_of(b.steamid)
    demo_a, demo_b = (store.demo_evidence_key(ref.demo_id) for ref in (a, b))
    same_account = a.steamid == b.steamid
    if same_account:
        if demo_a == demo_b:
            raise CannotCompareError(
                "This is the same player in the same demo. Choose another player "
                "or another demo."
            )
        recordings_a = [r for r in recordings_a if r.demo_key == demo_a]
        recordings_b = [r for r in recordings_b if r.demo_key == demo_b]
    if not recordings_a or not recordings_b:  # opted out a moment ago
        raise UnknownSpeakerError("One of these players is no longer stored.")

    # One pair of demos, one vote: a long demo does not count more than a short
    # one. Each vote is as good as the shorter of its two recordings.
    pairs = [(ra, rb) for ra in recordings_a for rb in recordings_b]
    scores = [embedder.cosine(ra.vector, rb.vector) for ra, rb in pairs]
    score = float(np.median(scores))
    speech_sec = float(
        np.median([min(ra.speech_sec, rb.speech_sec) for ra, rb in pairs])
    )
    fewest_recordings = min(len(recordings_a), len(recordings_b))
    limits = decision_limits.limits_for(speech_sec)
    preprocessing = sorted({p for pair in pairs for r in pair for p in r.preprocessing})

    verdict = limits.verdict(score)
    middle = (limits.different_below + limits.same_from) / 2
    share_same = float(np.mean([s >= middle for s in scores]))
    agreement = max(share_same, 1 - share_same)
    votes = {limits.verdict(s) for s in scores}
    disagree = {"same", "different"} <= votes
    if verdict != "unclear" and agreement < decision_limits.MIN_AGREEMENT:
        verdict, disagree = "unclear", True

    # Audio with and without silence removal gives slightly different scores.
    reliable = verdict != "unclear" and not disagree and len(preprocessing) == 1
    warnings = {
        "single_recording": fewest_recordings == 1,
        "short_speech": speech_sec < decision_limits.SHORT_SPEECH_SEC,
        "same_match": demo_a == demo_b,
        "same_account": same_account,
        "recordings_disagree": disagree,
    }
    return Comparison(
        a=speaker_a,
        b=speaker_b,
        recordings_a=len(recordings_a),
        recordings_b=len(recordings_b),
        verdict=verdict,
        confidence=limits.confidence if reliable else "low",
        position=scale_position(score, limits, verdict),
        score=score,
        warnings=[name for name, applies in warnings.items() if applies],
        pair_scores=scores,
        agreement=agreement,
        compared_speech_sec=speech_sec,
        limits=limits,
        preprocessing=preprocessing,
    )


def closest_players(a: SpeakerRef, other_demo_id: int) -> list[Comparison]:
    """Compare a player with everyone usable in a demo, most similar first."""
    if store.get_demo(other_demo_id) is None:
        raise UnknownSpeakerError("This demo does not exist.")
    store.require_not_opted_out(a.steamid)
    _usable_speaker(a)
    results = []
    for speaker in store.speakers_in_demo(other_demo_id):
        candidate = SpeakerRef(other_demo_id, speaker.steamid)
        if not speaker.usable:
            continue
        try:
            results.append(compare_players(a, candidate))
        except CannotCompareError:  # the player's own recording
            continue
        except (store.OptedOutError, UnknownSpeakerError):
            # Opted out during the search: the candidate is left out, but the
            # chosen player must be refused.
            store.require_not_opted_out(a.steamid)
    return sorted(results, key=lambda r: (r.position, r.score), reverse=True)


def scale_position(score: float, limits: Limits, verdict: str) -> float:
    """Place a score on the 0 to 1 scale shown to the user.

    Below 0.4 is the "different" zone, above 0.6 the "same" zone. The position is
    kept inside the zone of the verdict, which can be "unclear" despite a high or
    low score when recordings disagree.
    """
    position = np.interp(
        score,
        [
            min(decision_limits.SCALE_LOWEST_SCORE, limits.different_below),
            limits.different_below,
            limits.same_from,
            max(decision_limits.SCALE_HIGHEST_SCORE, limits.same_from),
        ],
        [0.0, 0.4, 0.6, 1.0],
    )
    zone = {"different": (0.0, 0.39), "unclear": (0.4, 0.6), "same": (0.61, 1.0)}
    return round(float(np.clip(position, *zone[verdict])), 3)


def _usable_speaker(ref: SpeakerRef) -> Speaker:
    if store.get_demo(ref.demo_id) is None:
        raise UnknownSpeakerError("This demo does not exist.")
    speaker = store.get_speaker(ref.demo_id, ref.steamid)
    if speaker is None:
        raise UnknownSpeakerError("This player did not talk in this demo.")
    if not speaker.usable:
        raise CannotCompareError(
            f"{speaker.nickname or speaker.steamid} did not talk enough in this "
            "demo to be compared."
        )
    return speaker
