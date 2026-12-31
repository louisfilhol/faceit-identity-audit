# SPDX-License-Identifier: AGPL-3.0-only
"""Choose limits on dev-clean, measure them on test-clean, write the results.

Second half of the study: reads the cache of `reliability_embed.py` only, so it
reruns in under a minute and needs no speech model.

    cd voice-identity-linker
    python -m eval.reliability_report --librispeech LibriSpeech --cache CACHE
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Iterable
from itertools import combinations_with_replacement
from pathlib import Path

import numpy as np

from eval import reliability_charts as charts
from eval.reliability_embed import CONDITIONS, DURATIONS, read_table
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

DEV, TEST = "dev-clean", "test-clean"
CHAT = tuple(name for name in CONDITIONS if name != "clean")
# A wrong "same" accuses someone; a wrong "different" only misses a lead.
MAX_WRONG_SAME = 0.01
MAX_WRONG_DIFFERENT = 0.05
OTHER_LIMITS = {
    "config_before_study": Limits(different=0.45, same=0.55),
    "usual_ecapa_cutoff": Limits(different=0.25, same=0.40),
}


def load_recordings(
    cache: Path, split: str, condition: str, duration: int, sexes: dict[str, str]
) -> list[Recording]:
    found = []
    for path in sorted(cache.glob(f"{condition}-{split}-*.npz")):
        speaker = path.stem.rsplit("-", 1)[1]
        with np.load(path) as data:
            cached = {name: data[name] for name in data.files}
        for item in np.flatnonzero(cached["duration"] == duration):
            windows = cached["vectors"][cached["owners"] == item]
            # One window is the whole voiceprint: no averaging rule is involved.
            if len(windows) > 1:
                raise ValueError(f"{path.name}: excerpt longer than one window")
            found.append(
                Recording(
                    speaker=speaker,
                    sex=sexes[speaker],
                    chapter=str(cached["chapter"][item]),
                    book=str(cached["book"][item]),
                    condition=condition,
                    speech_sec=float(cached["speech_sec"][item]),
                    vector=windows[0] if len(windows) else None,
                )
            )
    return found


def count(trials: Trials) -> dict[str, int]:
    same = trials.same
    return {
        "same_pairs": int(same.sum()),
        "same_speakers": len(set(trials.speaker_a[same].tolist())),
        "different_pairs": int((~same).sum()),
        "different_speakers": len(
            {*trials.speaker_a[~same].tolist(), *trials.speaker_b[~same].tolist()}
        ),
    }


def measure(trials: Trials, limits: Limits, rounds: int) -> dict:
    """EER and answer rates, with 95% intervals over speakers."""
    values = {"eer": equal_error_rate(trials), **verdict_rates(trials, limits)}
    ranges = bootstrap(trials, limits, rounds) if rounds else {}
    rounded = {}
    for name, value in values.items():
        rounded[name] = {"value": round(value, 4)}
        if name in ranges:
            rounded[name]["ci95"] = [round(edge, 4) for edge in ranges[name]]
    return {**count(trials), **rounded}


def score_summary(trials: Trials) -> dict[str, list[float]]:
    """5th, 25th, 50th, 75th and 95th percentile of each kind of pair."""
    return {
        name: [
            round(float(q), 3)
            for q in np.nanpercentile(trials.score[mask], (5, 25, 50, 75, 95))
        ]
        for name, mask in (("same", trials.same), ("different", ~trials.same))
    }


def as_dict(limits: Limits) -> dict[str, float]:
    return {"different_below": limits.different, "same_from": limits.same}


def study(cache: Path, sexes: dict[str, str], rounds: int) -> dict:
    sides = {
        (split, condition, duration): load_recordings(
            cache, split, condition, duration, sexes
        )
        for split in (DEV, TEST)
        for condition in CONDITIONS
        for duration in DURATIONS
    }

    def chat(split: str, duration: int) -> list[Recording]:
        """Every voice-chat version of every recording of a split."""
        return [r for name in CHAT for r in sides[split, name, duration]]

    # Limits: dev speakers only, and same-sex pairs, because they are the hard
    # ones. The app cannot tell how noisy a demo is, so the targets must hold for
    # each pairing of voice-chat qualities, not only on average.
    limits, dev = {}, {}
    for duration in DURATIONS:
        limits[duration] = choose_limits(
            [
                make_trials(
                    sides[DEV, one, duration], sides[DEV, other, duration]
                ).without_mixed_sex()
                for one, other in combinations_with_replacement(CHAT, 2)
            ],
            MAX_WRONG_SAME,
            MAX_WRONG_DIFFERENT,
        )
        side = chat(DEV, duration)
        trials = make_trials(side, side).without_mixed_sex()
        dev[duration] = {
            **as_dict(limits[duration]),
            "measured_on_dev": measure(trials, limits[duration], 0),
        }

    # From here on, test speakers only, with the limits fixed above.
    test, by_condition, mismatched = {}, [], []
    for duration in DURATIONS:
        side = chat(TEST, duration)
        trials = make_trials(side, side)
        hard = trials.without_mixed_sex()
        kinds = {
            "same_sex": hard,
            "men_only": one_sex(side, "M"),
            "women_only": one_sex(side, "F"),
            "all_pairs": trials,
            # The same reader in another book is closer to another match.
            "same_sex_other_book": hard.keep(~hard.same | ~hard.same_book),
        }
        test[duration] = {
            name: measure(subset, limits[duration], rounds)
            for name, subset in kinds.items()
        }
        test[duration]["scores"] = score_summary(hard)
        test[duration]["other_limits"] = compare_limits(hard)
        for condition in CONDITIONS:
            side = sides[TEST, condition, duration]
            trials = make_trials(side, side).without_mixed_sex()
            by_condition.append(
                {
                    "seconds": duration,
                    "condition": condition,
                    **measure(trials, limits[duration], rounds),
                    "scores": score_summary(trials),
                    "other_limits": compare_limits(trials),
                }
            )
    for short in DURATIONS:
        for long in DURATIONS:
            if short < long:
                trials = make_trials(
                    chat(TEST, short), chat(TEST, long)
                ).without_mixed_sex()
                mismatched.append(
                    {
                        "seconds": [short, long],
                        "limits_of": short,
                        **measure(trials, limits[short], rounds),
                    }
                )
    return {
        "score": "cosine of the two recordings' voiceprints (embed_file_detailed)",
        "targets": {
            "wrong_same": MAX_WRONG_SAME,
            "wrong_different": MAX_WRONG_DIFFERENT,
            "chosen_on": f"{DEV}, same-sex pairs, "
            "in each pairing of voice-chat conditions",
        },
        "conditions": {
            name: {"opus_kbps": kbps, "speech_to_noise_db": snr}
            for name, (kbps, snr) in CONDITIONS.items()
        },
        "limits": dev,
        "test": test,
        "test_by_condition": by_condition,
        "test_mismatched_seconds": mismatched,
    }


def one_sex(side: Iterable[Recording], sex: str) -> Trials:
    kept = [r for r in side if r.sex == sex]
    return make_trials(kept, kept)


def compare_limits(trials: Trials) -> dict[str, dict[str, float]]:
    """The two kinds of wrong answer with limits that were not measured."""
    found = {}
    for name, limits in OTHER_LIMITS.items():
        rates = verdict_rates(trials, limits)
        found[name] = {
            **as_dict(limits),
            "different_said_same": round(rates["different_said_same"], 4),
            "same_said_different": round(rates["same_said_different"], 4),
        }
    return found


def print_table(results: dict) -> None:
    def cell(row: dict, name: str) -> str:
        value = row[name]
        text = f"{value['value']:6.1%}"
        if "ci95" in value and not math.isnan(value["ci95"][0]):
            text += f" [{value['ci95'][0]:.1%}-{value['ci95'][1]:.1%}]"
        return f"{text:<23}"

    names = ("eer", "different_said_same", "same_said_different")
    names += ("same_said_unclear", "different_said_unclear")
    print(f"{'':32}" + "".join(f"{name:<23}" for name in names))
    for seconds, row in results["limits"].items():
        print(f"limits {seconds}s: {row['different_below']} / {row['same_from']}")
        cells = "".join(cell(row["measured_on_dev"], n) for n in names)
        print(f"{'  dev':<32}{cells}")
        for kind, values in results["test"][seconds].items():
            if "eer" in values:
                cells = "".join(cell(values, n) for n in names)
                print(f"{'  test ' + kind:<32}{cells}")
        for values in results["test_by_condition"]:
            if values["seconds"] == seconds:
                cells = "".join(cell(values, n) for n in names)
                print(f"{'    ' + values['condition']:<32}{cells}")
    for values in results["test_mismatched_seconds"]:
        cells = "".join(cell(values, n) for n in names)
        print(f"{str(values['seconds']):<32}{cells}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--librispeech", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("eval/results"))
    parser.add_argument("--rounds", type=int, default=1000)
    args = parser.parse_args()
    sexes = read_table(args.librispeech / "SPEAKERS.TXT", 1)
    results = study(args.cache, sexes, args.rounds)
    args.output.mkdir(parents=True, exist_ok=True)
    text = json.dumps(results, indent=2) + "\n"
    (args.output / "reliability.json").write_text(text, encoding="utf-8")
    charts.write_all(json.loads(text), args.output)
    print_table(results)


if __name__ == "__main__":
    main()
