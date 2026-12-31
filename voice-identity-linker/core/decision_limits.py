# SPDX-License-Identifier: AGPL-3.0-only
"""When is a score "same", "different" or "unclear"?

This file is the only place that decides it. To change the limits, edit TABLE.

The values were measured on public speech made to sound like voice chat, see
eval/RESULTS.md. They aim for at most 1% wrong "same" and 5% wrong "different",
whatever the audio quality. They were not checked on real CS2 voices.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    """One row of the table: it applies from this much evidence upwards."""

    min_speech_sec: float  # speech in the shorter of two compared recordings
    different_below: float  # a lower score means "different"
    same_from: float  # this score or a higher one means "same"
    confidence: str  # of a "same" or "different" verdict

    def verdict(self, score: float) -> str:
        if score < self.different_below:
            return "different"
        if score >= self.same_from:
            return "same"
        return "unclear"


# Below this, the user is warned that there is little speech.
SHORT_SPEECH_SEC = 10.0

# The first row that fits is used, so the most demanding one comes first. "Same"
# starts higher with more speech because everyone's scores rise with it, those of
# different people too when both recordings are noisy.
#
# Only comparisons of one recording with one recording were measured. They are
# used for several recordings too, and nothing supports a "high" confidence yet.
TABLE = (
    Limits(30.0, different_below=0.35, same_from=0.59, confidence="medium"),
    Limits(SHORT_SPEECH_SEC, different_below=0.32, same_from=0.51, confidence="medium"),
    Limits(3.0, different_below=0.18, same_from=0.44, confidence="low"),
    # Too short to be measured: no score is low or high enough for an answer.
    Limits(0.0, different_below=-1.0, same_from=1.01, confidence="low"),
)

# With several demos, each pair of demos votes. Fewer votes than this on the
# side of the verdict makes it "unclear".
MIN_AGREEMENT = 0.75

# Scores drawn at the two ends of the scale on screen.
SCALE_LOWEST_SCORE = -0.10
SCALE_HIGHEST_SCORE = 0.90


def limits_for(speech_sec: float) -> Limits:
    """Return the limits for this many seconds of speech."""
    return next(row for row in TABLE if speech_sec >= row.min_speech_sec)
