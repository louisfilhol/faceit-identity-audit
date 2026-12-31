# SPDX-License-Identifier: AGPL-3.0-only
"""Pair scoring, error rates, and limit selection for the reliability study.

Numpy only: this half can be tested without the speech model.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Recording:
    speaker: str
    sex: str
    chapter: str
    book: str
    condition: str
    speech_sec: float  # speech the application kept, after its own VAD
    vector: np.ndarray | None  # None: too little speech, the app gives no answer


@dataclass(frozen=True)
class Trials:
    """Comparisons of one recording against one recording."""

    score: np.ndarray  # NaN when either side was unusable
    speaker_a: np.ndarray  # index into `speakers`
    speaker_b: np.ndarray
    same_sex: np.ndarray
    same_book: np.ndarray
    speakers: tuple[str, ...]

    @property
    def same(self) -> np.ndarray:
        return self.speaker_a == self.speaker_b

    def keep(self, mask: np.ndarray) -> Trials:
        return Trials(
            self.score[mask],
            self.speaker_a[mask],
            self.speaker_b[mask],
            self.same_sex[mask],
            self.same_book[mask],
            self.speakers,
        )

    def without_mixed_sex(self) -> Trials:
        return self.keep(self.same_sex)


@dataclass(frozen=True)
class Limits:
    """Below `different`: different voices. From `same` up: same voice."""

    different: float
    same: float


def make_trials(side_a: Sequence[Recording], side_b: Sequence[Recording]) -> Trials:
    """Compare every recording of one side with every one of the other.

    Two excerpts of one chapter are never compared: that would measure the
    session, not the voice. Pass the same list twice for a symmetric setting;
    each unordered pair is then counted once.
    """
    symmetric = side_a is side_b
    speakers = tuple(sorted({r.speaker for r in (*side_a, *side_b)}))
    index = {speaker: i for i, speaker in enumerate(speakers)}

    def stack(side: Sequence[Recording]) -> np.ndarray:
        size = next(r.vector.shape[0] for r in side if r.vector is not None)
        rows = [np.full(size, np.nan) if r.vector is None else r.vector for r in side]
        matrix = np.asarray(rows, dtype=np.float64)
        return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)

    def column(side: Sequence[Recording], name: str) -> np.ndarray:
        return np.array([getattr(r, name) for r in side])

    scores = stack(side_a) @ stack(side_b).T
    keep = column(side_a, "chapter")[:, None] != column(side_b, "chapter")[None, :]
    if symmetric:
        keep &= np.triu(np.ones_like(keep), 1)
    a, b = np.nonzero(keep)
    owner_a = np.array([index[r.speaker] for r in side_a])
    owner_b = np.array([index[r.speaker] for r in side_b])
    return Trials(
        score=scores[a, b],
        speaker_a=owner_a[a],
        speaker_b=owner_b[b],
        same_sex=column(side_a, "sex")[a] == column(side_b, "sex")[b],
        same_book=column(side_a, "book")[a] == column(side_b, "book")[b],
        speakers=speakers,
    )


def choose_limits(
    settings: Sequence[Trials], max_wrong_same: float, max_wrong_different: float
) -> Limits:
    """Limits that meet both targets in every setting, in steps of 0.01.

    One cutoff is the lowest that meets the `same` target, the other the highest
    that meets the `different` target. When voices overlap, the scores between
    them are ambiguous. When voices are well apart, few pairs of either kind
    score between them. Either way that zone is `unclear`, so the lower cutoff
    always ends `different` and the higher one always starts `same`.
    """
    same, different = -math.inf, math.inf
    for trials in settings:
        scored = trials.keep(~np.isnan(trials.score))
        impostors = np.sort(scored.score[~scored.same])
        targets = np.sort(scored.score[scored.same])
        if not impostors.size or not targets.size:
            raise ValueError("limits need same-speaker and different-speaker pairs")
        # The highest score that must stay out of `same`, then the lowest that
        # must stay out of `different`.
        allowed = math.floor(max_wrong_same * impostors.size)
        highest = impostors[max(impostors.size - allowed - 1, 0)]
        same = max(same, (math.floor(highest * 100) + 1) / 100)
        allowed = math.floor(max_wrong_different * targets.size)
        lowest = targets[min(allowed, targets.size - 1)]
        different = min(different, math.floor(lowest * 100) / 100)
    return Limits(different=min(different, same), same=max(different, same))


def _equal_error_rate(
    order_same: np.ndarray, order_weight: np.ndarray
) -> tuple[float, int]:
    """EER of trials already sorted by score; also the crossing position."""
    target = np.where(order_same, order_weight, 0.0)
    impostor = np.where(order_same, 0.0, order_weight)
    rejected = np.concatenate(([0.0], np.cumsum(target))) / target.sum()
    accepted = 1.0 - np.concatenate(([0.0], np.cumsum(impostor))) / impostor.sum()
    at = int(np.argmin(np.abs(rejected - accepted)))
    return float((rejected[at] + accepted[at]) / 2), at


def equal_error_rate(trials: Trials) -> float:
    scored = trials.keep(~np.isnan(trials.score))
    order = np.argsort(scored.score, kind="stable")
    return _equal_error_rate(scored.same[order], np.ones(order.size))[0]


def verdict_rates(
    trials: Trials, limits: Limits, weight: np.ndarray | None = None
) -> dict[str, float]:
    """Share of each answer. An unusable recording counts as `unclear`."""
    weight = np.ones(trials.score.size) if weight is None else weight
    says_same = trials.score >= limits.same
    says_different = trials.score < limits.different
    rates = {}
    for truth, mask in (("same", trials.same), ("different", ~trials.same)):
        total = weight[mask].sum()

        def share(answer: np.ndarray, mask=mask, total=total) -> float:
            return float(weight[mask & answer].sum() / total) if total else math.nan

        rates[f"{truth}_said_same"] = share(says_same)
        rates[f"{truth}_said_different"] = share(says_different)
        rates[f"{truth}_said_unclear"] = share(~says_same & ~says_different)
    return rates


def bootstrap(
    trials: Trials, limits: Limits, rounds: int = 1000, seed: int = 0
) -> dict[str, tuple[float, float]]:
    """95% intervals for the EER and every rate, resampling whole speakers.

    Pairs that share a speaker are not independent, so resampling pairs would
    give intervals that are far too narrow. A speaker drawn n times counts n
    times; a pair of speakers counts for the product of both.
    """
    rng = np.random.default_rng(seed)
    count = len(trials.speakers)
    usable = np.flatnonzero(~np.isnan(trials.score))
    order = usable[np.argsort(trials.score[usable], kind="stable")]
    same = trials.same
    draws: dict[str, list[float]] = {}
    for _ in range(rounds):
        drawn = np.bincount(rng.integers(0, count, count), minlength=count)
        weight = drawn[trials.speaker_a] * np.where(same, 1, drawn[trials.speaker_b])
        if not weight[same].any() or not weight[~same].any():
            continue
        values = verdict_rates(trials, limits, weight.astype(float))
        values["eer"] = _equal_error_rate(same[order], weight[order].astype(float))[0]
        for name, value in values.items():
            draws.setdefault(name, []).append(value)
    return {
        name: tuple(float(q) for q in np.nanpercentile(values, (2.5, 97.5)))
        for name, values in draws.items()
    }
