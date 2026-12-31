# SPDX-License-Identifier: AGPL-3.0-only
"""Embed LibriSpeech excerpts, clean and degraded like in-game voice chat.

First half of the one-recording-against-one-recording study (see RESULTS.md).
Every excerpt goes through the application's own `embed_file_detailed`, so
resampling, voice activity detection and windowing are the real ones. Results
are cached per speaker and condition; `reliability_report.py` only reads that cache.

    cd voice-identity-linker
    python -m eval.reliability_embed --librispeech LibriSpeech --cache CACHE
"""

from __future__ import annotations

import argparse
import logging
import multiprocessing
import os
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
SPLITS = ("test-clean", "dev-clean")
DURATIONS = (3, 10, 30)
MAX_CHAPTERS = 3
MIN_CHAPTER_SEC = 50  # enough for one excerpt of 30 s of speech

# Opus bitrate in kbit/s, then speech-to-noise ratio in dB.
CONDITIONS: dict[str, tuple[int | None, float | None]] = {
    "clean": (None, None),
    "opus24": (24, None),
    "opus12": (12, None),
    "noise15": (24, 15.0),
    "noise5": (12, 5.0),
}


def read_table(path: Path, column: int) -> dict[str, str]:
    """Map the first column of a LibriSpeech metadata file to another one."""
    rows = (
        line.split("|")
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith(";")
    )
    return {row[0].strip(): row[column].strip() for row in rows}


def pick_chapters(
    seconds: dict[str, float], books: dict[str, str], limit: int = MAX_CHAPTERS
) -> list[str]:
    """Longest chapters first, but one from each book before a second one."""
    usable = [c for c in seconds if seconds[c] >= MIN_CHAPTER_SEC]
    usable.sort(key=lambda c: (-seconds[c], c))
    seen: dict[str, int] = {}
    ranked = []
    for order, chapter in enumerate(usable):
        nth = seen.get(books[chapter], 0)
        seen[books[chapter]] = nth + 1
        ranked.append((nth, order, chapter))
    return [chapter for _, _, chapter in sorted(ranked)[:limit]]


def pink_noise(samples: int, rng: np.random.Generator) -> np.ndarray:
    spectrum = np.fft.rfft(rng.standard_normal(samples))
    bins = np.arange(len(spectrum))
    bins[0] = 1
    noise = np.fft.irfft(spectrum / np.sqrt(bins), samples)
    return noise / noise.std()


def opus_round_trip(wav: np.ndarray, kbps: int, out: Path) -> None:
    """Encode as 24 kHz voice-mode Opus, decode to a 48 kHz float WAV."""
    base = ["ffmpeg", "-y", "-loglevel", "error", "-threads", "1"]
    encoded = subprocess.run(
        base
        + ["-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "-"]
        + ["-ar", "24000", "-c:a", "libopus", "-application", "voip"]
        + ["-b:a", f"{kbps}k", "-f", "ogg", "-"],
        input=wav.astype("<f4").tobytes(),
        capture_output=True,
        check=True,
    ).stdout
    subprocess.run(
        base + ["-i", "-", "-ar", "48000", "-c:a", "pcm_f32le", str(out)],
        input=encoded,
        check=True,
    )


def degrade(
    wav: np.ndarray, speech_rms: float, condition: str, seed: str, out: Path
) -> None:
    """Write `wav` to `out` as it would sound under one condition."""
    import soundfile

    kbps, snr = CONDITIONS[condition]
    if snr is not None:
        rng = np.random.default_rng(zlib.crc32(seed.encode()))
        wav = wav + pink_noise(len(wav), rng) * speech_rms / 10 ** (snr / 20)
    peak = float(np.abs(wav).max())
    if peak > 0.99:
        wav = wav * (0.99 / peak)
    if kbps is None:
        soundfile.write(out, wav, SAMPLE_RATE, subtype="FLOAT")
    else:
        opus_round_trip(wav, kbps, out)


def speech_regions(wav: np.ndarray) -> list[tuple[int, int]]:
    """Speech regions of clean audio, with the application's VAD settings."""
    import config
    import torch
    from core import audio
    from silero_vad import get_speech_timestamps

    found = get_speech_timestamps(
        torch.from_numpy(wav),
        audio._load_vad_model(),
        sampling_rate=SAMPLE_RATE,
        threshold=config.VAD_THRESHOLD,
        min_speech_duration_ms=config.VAD_MIN_SPEECH_MS,
        min_silence_duration_ms=config.VAD_MIN_SILENCE_MS,
        speech_pad_ms=config.VAD_SPEECH_PAD_MS,
    )
    return [(item["start"], item["end"]) for item in found]


def excerpt_end(regions: list[tuple[int, int]], seconds: float) -> int | None:
    """Sample index where `seconds` of speech have been heard, or None."""
    missing = int(seconds * SAMPLE_RATE)
    for start, end in regions:
        if end - start >= missing:
            return start + missing
        missing -= end - start
    return None


def load_chapter(folder: Path) -> np.ndarray:
    import soundfile

    return np.concatenate(
        [
            soundfile.read(path, dtype="float32")[0]
            for path in sorted(folder.glob("*.flac"))
        ]
    )


def embed_speaker(task: tuple[Path, Path, str, str, str]) -> tuple[str, int, float]:
    """Embed the start of each chosen chapter, at every duration."""
    root, cache, condition, split, speaker = task
    import soundfile
    from core import embedder

    started = time.time()
    books = read_table(root / "CHAPTERS.TXT", 5)
    folder = root / split / speaker
    seconds = {
        chapter.name: sum(soundfile.info(p).duration for p in chapter.glob("*.flac"))
        for chapter in folder.iterdir()
    }
    items, vectors, owners = [], [], []
    with tempfile.TemporaryDirectory() as directory:
        sound = Path(directory) / "excerpt.wav"
        for chapter in pick_chapters(seconds, books):
            wav = load_chapter(folder / chapter)[: MIN_CHAPTER_SEC * SAMPLE_RATE]
            regions = speech_regions(wav)
            for duration in DURATIONS:
                end = excerpt_end(regions, duration)
                if end is None:
                    continue
                part = wav[:end]
                speech = np.concatenate([part[a:b] for a, b in regions if a < end])
                rms = float(np.sqrt(np.mean(speech**2)))
                degrade(part, rms, condition, f"{chapter}/{condition}", sound)
                measured = 0.0
                try:
                    result = embedder.embed_file_detailed(sound)
                    measured = result.speech_seconds
                    vectors += result.chunk_vectors
                    owners += [len(items)] * len(result.chunk_vectors)
                except embedder.NotEnoughSpeechError:
                    pass  # kept without a vector: counted as unusable
                items.append((chapter, duration, measured))
    columns = list(zip(*items, strict=True))
    name = f"{condition}-{split}-{speaker}"
    partial = cache / f"{name}.partial"
    with partial.open("wb") as handle:
        np.savez(
            handle,
            chapter=np.array(columns[0]),
            book=np.array([books[c] for c in columns[0]]),
            duration=np.array(columns[1]),
            speech_sec=np.array(columns[2], dtype=np.float32),
            vectors=np.array(vectors, dtype=np.float32).reshape(-1, 192),
            owners=np.array(owners, dtype=np.int32),
        )
    partial.rename(cache / f"{name}.npz")
    return name, len(items), time.time() - started


def _start_worker() -> None:
    import torch

    torch.set_num_threads(1)  # more threads did not make the model faster
    logging.disable(logging.WARNING)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--librispeech", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--limit", type=int, help="speakers per split, for a trial run")
    parser.add_argument("--conditions", nargs="+", default=list(CONDITIONS))
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    os.environ["OMP_NUM_THREADS"] = "1"

    tasks = []
    for condition in args.conditions:
        for split in SPLITS:
            speakers = sorted(p.name for p in (args.librispeech / split).iterdir())
            tasks += [
                (args.librispeech, args.cache, condition, split, speaker)
                for speaker in speakers[: args.limit]
                if not (args.cache / f"{condition}-{split}-{speaker}.npz").exists()
            ]
    # One process per worker, started fresh: torch and fork do not mix.
    context = multiprocessing.get_context("spawn")
    with context.Pool(args.workers, _start_worker) as pool:
        for done, (name, count, took) in enumerate(
            pool.imap_unordered(embed_speaker, tasks), start=1
        ):
            print(f"[{done}/{len(tasks)}] {name}: {count} in {took:.0f}s", flush=True)


if __name__ == "__main__":
    main()
