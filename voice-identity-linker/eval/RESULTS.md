# How reliable is comparing one recording with one recording?

The app gives a similarity score to two voices, then answers *same*, *different*
or *unclear*. This study measures how often that answer is right when there is
only **one recording of each player**, and sets the limits from data.

**Short answer: on this test speech, one recording each is enough from about
10 seconds of speech.** On 40 people the limits had never seen, with simulated
voice-chat quality:

| Speech on each side | Limits: *different* below / *same* from | Wrong *same* | Wrong *different* | *Unclear*, same person | *Unclear*, different people | Equal error rate |
|---|---|---|---|---|---|---|
| 3 s | 0.18 / 0.44 | 0.1% (0.0–0.4) | 2.9% (0.0–7.1) | 34% (26–43) | 21% (15–29) | 5.8% (2.9–9.8) |
| 10 s | 0.32 / 0.51 | 0.1% (0.0–0.2) | 0.2% (0.0–0.7) | 11% (5–18) | 5% (3–9) | 1.4% (0.5–2.5) |
| 30 s | 0.35 / 0.59 | <0.1% (0.0–0.1) | 0.1% (0.0–0.4) | 10% (4–18) | 5% (2–8) | 1.0% (0.2–1.7) |

Only pairs of the same sex are counted, because they are the hard ones. Brackets
are 95% intervals over speakers. **These figures come from audiobooks made to
sound like voice chat, not from CS2.** Expect real matches to be harder.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/scores-dark.svg">
  <img alt="Scores of same-person and different-person pairs for 3, 10 and 30 seconds of speech, in five audio qualities. The two groups overlap at 3 seconds and are mostly apart from 10 seconds." src="results/scores-light.svg">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/errors-dark.svg">
  <img alt="Share of wrong and unclear answers for 3, 10 and 30 seconds of speech. Wrong answers are rare from 10 seconds; about one same-person pair in ten is unclear." src="results/errors-light.svg">
</picture>

## What it means

- **3 seconds is too short to rely on.** A third of same-person pairs get no
  answer, and in loud noise 7% (0–18) are wrongly called *different*.
- **Loud noise on both sides is the main danger.** Two strangers then sound more
  alike, because the noise is alike. This is why *same* starts so high: with the
  usual cutoff for this model (0.40), 12% of strangers would be called the same
  person at 30 s. With these limits it is 0.4% (0.0–1.3).
- **Men look a little harder than women.** Between men, 8% of strangers are
  *unclear* at 10 s against 3% between women, and wrong *same* is 0.2% against
  under 0.1%. The intervals overlap: 20 people of each is too few to be sure.
- **With uneven recordings, the shorter one decides.** Using its limits, 3 s
  against 30 s gives 0.3% wrong *same*, and 10 s against 30 s gives 0.1%.
- **Testing many players adds up.** A small risk per pair becomes a real one when
  a voice is compared with a whole server. A *same* is a lead, never proof.

## Recommended limits

"Seconds" is speech left after silence removal, in the shorter recording.

| From | Recordings each | *different* below | *same* from | Confidence | Basis |
|---|---|---|---|---|---|
| 30 s | 1 | 0.35 | 0.59 | medium | measured at 30 s; longer is extrapolated |
| 10 s | 1 | 0.32 | 0.51 | medium | measured |
| 3 s | 1 | 0.18 | 0.44 | low | measured |
| under 3 s | any | – | – | – | always *unclear*; not measured |

Several recordings per player were **not measured**. Keep the one-recording
limits for them; nothing here supports looser limits or a "high" confidence.

## Method

- **Speech:** [LibriSpeech](https://www.openslr.org/12) (CC BY 4.0). Limits were
  chosen on the 40 speakers of dev-clean, then measured on the 40 different
  speakers of test-clean. Each set has 20 women and 20 men.
- **Two recordings** of a person are two different chapters, up to three per
  person. 9 people in dev-clean and 11 in test-clean have a single chapter: they
  only appear in different-person pairs. Test-clean gives 57 same-person and
  1,644 different-person chapter pairs of the same sex; each is heard in all 16
  combinations of voice-chat quality.
- **Voice chat** is simulated with Opus at 24 or 12 kbit/s, alone or with pink
  noise: 15 dB below the voice at 24 kbit/s, 5 dB below at 12 kbit/s.
- **Score:** the app's own code, with its silence removal and ECAPA model, then
  the cosine between the two voiceprints.
- **Target:** at most 1% wrong *same* and 5% wrong *different* on dev-clean, in
  *every* pairing of voice-chat qualities, because the app cannot tell how noisy
  a demo is. *Same* is stricter since a wrong one accuses someone.
- **Order of work:** the target was settled on dev-clean before any error rate was
  computed on test-clean. Only a few test-clean scores were seen earlier, to pick
  the sample clips of the demo page.
- **Intervals:** 1,000 bootstrap rounds that resample speakers, not pairs.

## Limits of this study

- Calm, read English audiobooks. No shouting, slang, other languages, game sound,
  keyboard, voice changer or real CS2 codec settings.
- Chapters of one book are often read in one place with one microphone, which
  helps. For people heard in two different books, *unclear* rises to 14% at 30 s.
- 29 test speakers have a same-person pair, so an observed 0% can still hide a
  real rate of several percent. On dev-clean, wrong *different* was 2.8% at 10
  and 30 s, nearly all from two readers whose chapters sound very different.
- Limits should be checked again on real, labelled matches
  ([DATASET.md](DATASET.md)).

## Reproduce

Needs the packages of the root `requirements.lock`, ffmpeg with libopus, and
`dev-clean.tar.gz` and `test-clean.tar.gz` extracted into `LibriSpeech/`. The
first command took 35 minutes on a laptop, the second takes 20 seconds.

```bash
cd voice-identity-linker
python -m eval.reliability_embed --librispeech LibriSpeech --cache /tmp/voice-eval
python -m eval.reliability_report --librispeech LibriSpeech --cache /tmp/voice-eval
```

Every figure is in [`results/reliability.json`](results/reliability.json).
