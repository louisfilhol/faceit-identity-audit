# SPDX-License-Identifier: AGPL-3.0-only
"""The reliability study's statistics, checked without the speech model."""

from __future__ import annotations

import unittest

import numpy as np
from eval.reliability_embed import SAMPLE_RATE, excerpt_end, pick_chapters
from eval.reliability_stats import (
    Limits,
    Recording,
    Trials,
    bootstrap,
    choose_limits,
    equal_error_rate,
    make_trials,
    verdict_rates,
)


def recording(speaker, chapter, vector, sex="M", book="b"):
    vector = None if vector is None else np.array(vector, dtype=np.float32)
    return Recording(speaker, sex, chapter, book, "clean", 10.0, vector)


def trials(same, different, speakers=("a", "b")):
    """Trials from plain score lists: a vs a, then a vs b."""
    size = len(same) + len(different)
    return Trials(
        score=np.array([*same, *different], dtype=float),
        speaker_a=np.zeros(size, dtype=int),
        speaker_b=np.array([0] * len(same) + [1] * len(different)),
        same_sex=np.ones(size, dtype=bool),
        same_book=np.zeros(size, dtype=bool),
        speakers=speakers,
    )


class PairingTests(unittest.TestCase):
    def test_pairs_are_counted_once_and_never_within_a_chapter(self):
        side = [
            recording("a", "1", [1, 0]),
            recording("a", "1", [1, 0]),
            recording("a", "2", [2, 0]),
            recording("b", "3", [0, 3], sex="F"),
        ]
        result = make_trials(side, side)
        # Six unordered pairs, minus the one inside chapter 1.
        self.assertEqual(result.score.size, 5)
        self.assertEqual(result.same.sum(), 2)
        np.testing.assert_allclose(result.score[result.same], 1.0)
        np.testing.assert_allclose(result.score[~result.same], 0.0)
        self.assertEqual(result.without_mixed_sex().score.size, 2)

    def test_two_different_sides_are_fully_crossed(self):
        short = [recording("a", "1", [1, 0]), recording("b", "2", [0, 1])]
        long = [recording("a", "3", [1, 0]), recording("b", "4", [0, 1])]
        result = make_trials(short, long)
        self.assertEqual((result.same.sum(), (~result.same).sum()), (2, 2))

    def test_too_little_speech_is_an_unclear_answer(self):
        side = [
            recording("a", "1", [1, 0]),
            recording("a", "2", None),
            recording("b", "3", [0, 1]),
        ]
        rates = verdict_rates(make_trials(side, side), Limits(0.3, 0.5))
        self.assertEqual(rates["same_said_unclear"], 1.0)
        self.assertEqual(rates["different_said_unclear"], 0.5)
        self.assertEqual(rates["different_said_different"], 0.5)


class LimitTests(unittest.TestCase):
    def test_limits_meet_both_targets_with_the_verdict_rule(self):
        rng = np.random.default_rng(1)
        data = trials(rng.normal(0.6, 0.15, 500), rng.normal(0.2, 0.15, 5000))
        limits = choose_limits([data], max_wrong_same=0.01, max_wrong_different=0.05)
        rates = verdict_rates(data, limits)
        self.assertLessEqual(rates["different_said_same"], 0.01)
        self.assertLessEqual(rates["same_said_different"], 0.05)
        # One step less strict would miss each target.
        looser = Limits(limits.different + 0.01, limits.same - 0.01)
        rates = verdict_rates(data, looser)
        self.assertGreater(rates["different_said_same"], 0.01)
        self.assertGreater(rates["same_said_different"], 0.05)

    def test_the_gap_between_well_separated_voices_is_unclear(self):
        limits = choose_limits([trials([0.8, 0.9], [0.1, 0.2])], 0.0, 0.0)
        self.assertEqual(limits, Limits(different=0.21, same=0.8))

    def test_the_hardest_setting_decides(self):
        easy = trials([0.8, 0.9], [0.1, 0.2])
        noisy = trials([0.3, 0.9], [0.1, 0.55])
        limits = choose_limits([easy, noisy], 0.0, 0.0)
        self.assertEqual(limits, Limits(different=0.3, same=0.56))

    def test_one_kind_of_pair_is_not_enough(self):
        with self.assertRaises(ValueError):
            choose_limits([trials([0.8], [])], 0.01, 0.05)


class ErrorRateTests(unittest.TestCase):
    def test_equal_error_rate(self):
        self.assertEqual(equal_error_rate(trials([0.8, 0.9], [0.1, 0.2])), 0.0)
        mixed = trials([0.1, 0.7, 0.8, 0.9], [0.2, 0.3, 0.4, 0.75])
        self.assertAlmostEqual(equal_error_rate(mixed), 0.25)

    def test_bootstrap_resamples_speakers_not_pairs(self):
        # Two speakers always match themselves, one never does.
        side = []
        for name, first, second in (
            ("a", [1, 0, 0], [1, 0, 0]),
            ("b", [0, 1, 0], [0, 1, 0]),
            ("c", [0, 1, 0], [0, 0, 1]),
        ):
            side.append(recording(name, f"{name}1", first))
            side.append(recording(name, f"{name}2", second))
        data = make_trials(side, side)
        low, high = bootstrap(data, Limits(0.3, 0.5), rounds=200)["same_said_different"]
        self.assertLess(low, 1 / 3)
        self.assertGreater(high, 1 / 3)


class ExcerptTests(unittest.TestCase):
    def test_other_books_come_before_a_second_chapter_of_one_book(self):
        seconds = {"1": 300, "2": 200, "3": 100, "4": 20}
        books = {"1": "x", "2": "x", "3": "y", "4": "z"}
        self.assertEqual(pick_chapters(seconds, books, limit=2), ["1", "3"])

    def test_excerpt_counts_speech_not_silence(self):
        second = SAMPLE_RATE
        regions = [(second, 3 * second), (5 * second, 9 * second)]
        self.assertEqual(excerpt_end(regions, 3), 6 * second)
        self.assertIsNone(excerpt_end(regions, 7))


if __name__ == "__main__":
    unittest.main()
