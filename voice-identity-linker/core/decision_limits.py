# SPDX-License-Identifier: AGPL-3.0-only
"""When is a score "same", "different" or "unclear"?

This file is the only place that decides it. To change the limits, edit TABLE.

PROVISIONAL VALUES: they start from the usual same/different cutoff of the ECAPA
model (a cosine of about 0.25) and leave an unclear zone above it. They have not
been measured on game voice chat yet.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    """One row of the table: it applies from this much evidence upwards."""

    min_speech_sec: float  # speech in the shorter of two compared recordings
    min_recordings: int  # demos of the player who has fewer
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
SHORT_SPEECH_SEC = 15.0

# The first row that fits is used, so the most demanding one comes first. Less
# speech makes scores less stable, hence the wider unclear zone. A row for one
# recording can never have a "high" confidence.
TABLE = (
    Limits(30.0, 2, different_below=0.28, same_from=0.38, confidence="high"),
    Limits(SHORT_SPEECH_SEC, 1, 0.25, 0.40, confidence="medium"),
    Limits(5.0, 1, 0.20, 0.45, confidence="low"),
    Limits(0.0, 1, 0.15, 0.50, confidence="low"),
)

# With several demos, each pair of demos votes. Fewer votes than this on the
# side of the verdict makes it "unclear".
MIN_AGREEMENT = 0.75

# Scores drawn at the two ends of the scale on screen.
SCALE_LOWEST_SCORE = -0.10
SCALE_HIGHEST_SCORE = 0.90


def limits_for(speech_sec: float, recordings: int) -> Limits:
    """Return the limits for this amount of evidence."""
    return next(
        row
        for row in TABLE
        if speech_sec >= row.min_speech_sec and recordings >= row.min_recordings
    )
