# SPDX-License-Identifier: AGPL-3.0-only
from __future__ import annotations

import unittest
from dataclasses import replace

import numpy as np
from core import compare, decision_limits, store
from core.compare import SpeakerRef

from tests.helpers import TempDataTestCase, embedding_output

ALICE = "76561198000000001"
BOB = "76561198000000002"


def voice_scoring(score: float) -> np.ndarray:
    """A voiceprint whose cosine with voice_scoring(1.0) is `score`."""
    vector = np.zeros(192, dtype=np.float32)
    vector[0], vector[1] = score, np.sqrt(1 - score**2)
    return vector


class CompareTestCase(TempDataTestCase):
    def record(
        self, demo: str, steamid: str, score: float, seconds: float = 60.0, **changes
    ) -> SpeakerRef:
        """Store one recording, as an ingest of `demo` would."""
        vector = voice_scoring(score)
        embedded = replace(
            embedding_output(),
            vector=vector,
            chunk_vectors=(vector,),
            chunk_seconds=(seconds,),
            speech_seconds=seconds,
            **changes,
        )
        demo_id, _ = store.add_clip(steamid, embedded, source="local", path=demo)
        return SpeakerRef(demo_id, steamid)


class OneRecordingEachTest(CompareTestCase):
    def test_identical_voices_are_the_same(self):
        result = compare.compare_players(
            self.record("one.dem", ALICE, 1.0), self.record("two.dem", BOB, 1.0)
        )

        self.assertEqual(result.verdict, "same")
        self.assertAlmostEqual(result.score, 1.0, places=5)
        self.assertEqual(result.confidence, "medium")
        self.assertGreater(result.position, 0.6)
        self.assertEqual(result.warnings, ["single_recording"])

    def test_unrelated_voices_are_different(self):
        result = compare.compare_players(
            self.record("one.dem", ALICE, 1.0), self.record("two.dem", BOB, 0.0)
        )

        self.assertEqual(result.verdict, "different")
        self.assertEqual(result.confidence, "medium")
        self.assertLess(result.position, 0.4)

    def test_a_score_between_the_limits_is_unclear(self):
        limits = decision_limits.limits_for(speech_sec=60.0)
        middle = (limits.different_below + limits.same_from) / 2

        result = compare.compare_players(
            self.record("one.dem", ALICE, 1.0), self.record("two.dem", BOB, middle)
        )

        self.assertEqual((result.verdict, result.confidence), ("unclear", "low"))
        self.assertTrue(0.4 <= result.position <= 0.6)

    def test_little_speech_lowers_the_confidence(self):
        result = compare.compare_players(
            self.record("one.dem", ALICE, 1.0),
            self.record("two.dem", BOB, 1.0, seconds=3.0),
        )

        self.assertEqual((result.verdict, result.confidence), ("same", "low"))
        self.assertIn("short_speech", result.warnings)

    def test_mixed_preprocessing_lowers_the_confidence(self):
        result = compare.compare_players(
            self.record("one.dem", ALICE, 1.0),
            self.record("two.dem", BOB, 1.0, preprocessing="none"),
        )

        self.assertEqual((result.verdict, result.confidence), ("same", "low"))

    def test_two_players_of_one_match(self):
        result = compare.compare_players(
            self.record("one.dem", ALICE, 1.0), self.record("one.dem", BOB, 0.0)
        )

        self.assertIn("same_match", result.warnings)


class SeveralRecordingsTest(CompareTestCase):
    def test_agreeing_recordings_give_a_verdict_without_warnings(self):
        a = self.record("one.dem", ALICE, 1.0)
        self.record("two.dem", ALICE, 0.95)
        b = self.record("three.dem", BOB, 1.0)
        self.record("four.dem", BOB, 0.95)

        result = compare.compare_players(a, b)

        self.assertEqual((result.verdict, result.confidence), ("same", "medium"))
        self.assertEqual(result.warnings, [])
        self.assertEqual((result.recordings_a, result.recordings_b), (2, 2))
        self.assertEqual(len(result.pair_scores), 4)

    def test_a_long_recording_has_one_vote(self):
        a = self.record("long.dem", ALICE, 1.0, seconds=600.0)
        self.record("other.dem", ALICE, 0.0)
        b = self.record("three.dem", BOB, 1.0)
        self.record("four.dem", BOB, 1.0)

        result = compare.compare_players(a, b)

        self.assertEqual(result.verdict, "unclear")
        self.assertEqual(result.confidence, "low")
        self.assertIn("recordings_disagree", result.warnings)
        self.assertTrue(0.4 <= result.position <= 0.6)

    def test_same_account_compares_only_the_chosen_demos(self):
        a = self.record("one.dem", ALICE, 1.0)
        self.record("two.dem", ALICE, 1.0)
        c = self.record("three.dem", ALICE, 0.0)

        result = compare.compare_players(a, c)

        self.assertEqual(result.verdict, "different")
        self.assertEqual(result.warnings, ["single_recording", "same_account"])
        self.assertEqual((result.recordings_a, result.recordings_b), (1, 1))


class RefusedComparisonTest(CompareTestCase):
    def test_unknown_unusable_and_opted_out_players(self):
        a = self.record("one.dem", ALICE, 1.0)
        store.add_short_speakers([(BOB, "bob", 1.2)], source="local", path="one.dem")

        for b in (SpeakerRef(99, BOB), SpeakerRef(a.demo_id, "76561198000000009")):
            with self.assertRaises(compare.UnknownSpeakerError):
                compare.compare_players(a, b)
        with self.assertRaises(compare.CannotCompareError):
            compare.compare_players(a, SpeakerRef(a.demo_id, BOB))
        with self.assertRaises(compare.CannotCompareError):
            compare.compare_players(a, a)
        store.opt_out(BOB)
        with self.assertRaises(store.OptedOutError):
            compare.compare_players(a, SpeakerRef(a.demo_id, BOB))


class ClosestTest(CompareTestCase):
    def test_most_similar_first(self):
        a = self.record("one.dem", ALICE, 1.0)
        other = self.record("two.dem", BOB, 0.1)
        self.record("two.dem", "76561198000000003", 0.9)
        store.add_short_speakers(
            [("76561198000000004", "short", 1.0)], source="local", path="two.dem"
        )

        results = compare.closest_players(a, other.demo_id)

        self.assertEqual(
            [(r.b.steamid, r.verdict) for r in results],
            [("76561198000000003", "same"), (BOB, "different")],
        )

    def test_a_player_is_not_compared_with_their_own_recording(self):
        a = self.record("one.dem", ALICE, 1.0)
        self.record("one.dem", BOB, 0.1)

        results = compare.closest_players(a, a.demo_id)

        self.assertEqual([r.b.steamid for r in results], [BOB])


class DecisionLimitsTest(unittest.TestCase):
    """Rules that any new set of values must respect."""

    def test_the_table_is_consistent(self):
        for row in decision_limits.TABLE:
            self.assertLess(row.different_below, row.same_from)
            self.assertIn(row.confidence, ("low", "medium"))
        shortest_first = sorted(decision_limits.TABLE, key=lambda r: r.min_speech_sec)
        self.assertEqual(list(reversed(decision_limits.TABLE)), shortest_first)

    def test_under_three_seconds_there_is_never_an_answer(self):
        limits = decision_limits.limits_for(speech_sec=2.9)
        for score in (-1.0, 0.0, 1.0):
            self.assertEqual(limits.verdict(score), "unclear")

    def test_noisy_strangers_are_not_called_the_same(self):
        # Two different men reached 0.541 in the study, on 30 s of noisy speech.
        self.assertEqual(decision_limits.limits_for(28.0).verdict(0.50), "unclear")
        self.assertEqual(decision_limits.limits_for(30.0).verdict(0.541), "unclear")

    def test_position_always_agrees_with_the_verdict(self):
        for row in decision_limits.TABLE:
            for score in np.linspace(-1, 1, 401):
                verdict = row.verdict(float(score))
                position = compare.scale_position(float(score), row, verdict)
                zone = (
                    "different"
                    if position < 0.4
                    else "same"
                    if position > 0.6
                    else "unclear"
                )
                self.assertEqual(zone, verdict)
                self.assertTrue(0 <= position <= 1)


if __name__ == "__main__":
    unittest.main()
