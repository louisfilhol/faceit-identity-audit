# CS2 Voice Identity Linker

> **Responsible use:** Voiceprints can identify people, and by default this tool
> stores one for every player in a demo you ingest, without asking them. Keep
> demos and voiceprints private. A score is not proof: never use it to harass or
> publicly accuse someone. You are responsible for the laws that apply to you.

This optional component extracts per-player voice audio from Counter-Strike 2
demos, creates speaker embeddings, and compares score distributions across
independent demos. It powers the repository's web Voice workspace and also
provides a Typer CLI.

```text
.dem → csgove → per-player WAV → Silero VAD → SpeechBrain ECAPA embedding
                                                         ↓
                              local SQLite ← similarity/evidence aggregation
```

## Comparing two players

"Do these two players, in two demos, have the same voice?" is answered by
`POST /api/voice/compare`, even with one recording of each player:

- the verdict is `same`, `different`, or `unclear`;
- the confidence is `low` or `medium`. It is `low` when there is little speech,
  when recordings disagree, or when only some of them had silence removed.
  Nothing measured so far supports a high confidence;
- every stored demo of both players is used. Each pair of demos has one vote,
  however long the recordings are, and the score is the median of the votes. Two
  recordings of the same account are only compared with each other.

The score of a pair is the cosine between the mean voiceprints of the two
recordings. The limits that turn it into a verdict depend on the seconds of
speech, and are all in `core/decision_limits.py`. They were
[measured on public speech](eval/RESULTS.md) made to sound like voice chat, not
on real CS2 voices. Under 3 seconds of speech, the answer is always `unclear`.

| Endpoint, under `/api/voice` | Purpose |
|---|---|
| `GET /demos` | Ingested demos, newest first |
| `GET /demos/{demo_id}/speakers` | Who talked, and who has enough speech |
| `POST /compare` | Compare two players chosen in two demos |
| `POST /closest` | Rank the players of another demo by similarity |
| `GET /clips/{demo_id}/{steamid}` | Play up to 10 s of a player (MP3) |

## Stricter rule of the CLI

The CLI commands and the older `POST /verify` and `/match` endpoints use a
stricter rule that needs several demos per player. That verifier returns `same`, `different`, or `inconclusive`. A definitive
result requires multiple distinct demos for both players, compatible
preprocessing, a score outside the uncertainty band, and sufficient demo-pair
agreement. Long recordings do not receive extra voting weight simply because
they produce more windows.

There is no bundled validation dataset and no universal threshold claim. The
files in `eval/pairs/` are empty templates by design: real voices, player names,
and local paths must never be committed. `DEFAULT_THRESHOLD=0.5` is only a
starting point; tune it on labelled, speaker-disjoint development data and
report final performance on held-out speakers.

## Requirements and installation

- Linux x86_64.
- Python 3.11–3.12 for the unified install.
- `curl`, `unzip`, `ffmpeg`, and `zstd` (FACEIT demos are `.dem.zst`) on `PATH`.
- About 2–3 GB free for the CPU environment, extractor, and model;
  keep at least 5 GiB free for demo extraction.
- 4 GiB RAM minimum; 8 GiB recommended for long recordings.

From the repository root:

```bash
./setup.sh                    # pinned CPU dependencies + csgove
```

Setup uses the root `.venv`, verifies the `csgove` v3.1.6 archive checksum, and
creates this directory's ignored `.env` from `.env.example`. The SpeechBrain
model (~85 MB, plus cache metadata) downloads on the first voice operation.
Pre-cache it with `PREDOWNLOAD_MODEL=1 ./setup.sh`.

Set `HF_HUB_OFFLINE=1` only after the model is cached. With offline mode enabled
too early, model loading fails. A first setup usually takes 5–20 minutes,
depending on bandwidth and the local Python wheel cache.

## CLI

Run commands from this directory with the root interpreter:

```bash
../.venv/bin/python cli.py --help

# Ingest one demo, or every supported demo in a directory
../.venv/bin/python cli.py ingest path/to/match.dem.zst
../.venv/bin/python cli.py ingest path/to/demos/

# Limit embedding work to known player IDs
../.venv/bin/python cli.py ingest path/to/match.dem --only <steamid_a>,<steamid_b>

# Compare repeated evidence already in the local DB
../.venv/bin/python cli.py verify <steamid_a> <steamid_b>

# Target one player in a new demo against an embedded reference
../.venv/bin/python cli.py scan path/to/match.dem <steamid> --ref <reference_steamid>

# Search, cluster, and inspect local embeddings
../.venv/bin/python cli.py match <steamid> --k 10
../.venv/bin/python cli.py cluster <demo_id>
../.venv/bin/python cli.py players

# Exclude a player, list the excluded players, or lift an exclusion
../.venv/bin/python cli.py opt-out <steamid>
../.venv/bin/python cli.py opt-outs
../.venv/bin/python cli.py opt-in <steamid>
```

`ingest` exits with an error when the demo cannot be read, contains no voices, or
when none of its voices could be embedded, for example because the model is missing. A demo where everyone was skipped is a
normal result.

## Who is processed, and how to opt someone out

Every player in an ingested demo is processed by default: each voice that is long
enough is embedded, stored, and usable in `verify`, `match`, and `cluster`.
Players are not asked or notified. Voiceprints stay in the local database; the
tool does not upload them anywhere.

When a player asks to be left out, run `opt-out` with their SteamID64. It works
even if the player was never seen, and in one transaction it:

- deletes their voiceprints, their playable clips, the list of demos they talked
  in, their player record, and any entry in the
  `consent_log` table of an older database;
- adds their SteamID and the date to the exclusion list. That is the only record
  kept.

WAVs of that player kept with `DELETE_WAV_AFTER_EMBEDDING=0` are deleted too, and
so is any audio left by an ingest that was killed. An ingest that is still running
keeps its temporary WAVs, including that player's, until it ends: it cannot store
their voiceprint, and it deletes the WAVs when it finishes.
Later ingests report the player as `skipped_opted_out`: nothing about them is
embedded or stored, and their temporary WAV is always removed. `verify`, `match`,
and `scan` refuse an excluded SteamID with an explicit message.

`opt-in` only removes the SteamID from the list. Nothing is restored; ingest a
demo again to create new voiceprints.

What an opt-out does not reach:

- demo files, which still contain the voices of everyone who played. Delete them
  from `data/demos/` or wherever you keep them;
- backups and copies of the database, and files you exported from it, such as
  `generate-pairs` manifests;
- job results in the memory of a running web server, which list the SteamIDs and
  nicknames of a demo for up to `INGEST_JOB_RETENTION_HOURS`.

The web API offers the same operations: `GET /api/voice/opt-outs`, and `PUT` or
`DELETE /api/voice/opt-outs/{steamid}`. The dashboard has no screen for them yet.

## Web UI

Start the root web app with `./run.sh` and use the Voice Identity Linker tab.
Uploads are streamed, content-addressed, deduplicated, and processed in a
background job. The default 1 GiB upload limit and 5 GiB free-space floor can be
adjusted in `.env`. Uploading a demo again starts a new job that skips the
voices already stored. When two uploads contain the same match, one copy is kept
in `data/demos/`; files you put there yourself are never deleted.

## Local data and retention

Everything below `data/` is private runtime state and ignored:

```text
data/
├── demos/            retained input demos
├── wav/              audio extracted during an ingest
├── models/           local model files
└── voiceprints.db    embeddings, player metadata, clips, and exclusion list
```

For each voiceprint, the database also keeps up to 10 seconds of the player's
clearest speech, so that the user can listen to both voices. Demos ingested by
an earlier version have no clip. Players with too little speech are listed as
such, without a voiceprint or a clip.

Each ingest works in its own `data/wav/.ingest-*` directory, which is removed
when it ends. If the process is killed, the next ingest, `opt-out`, or web server
start removes it. By default only the original demo file remains; set
`DELETE_WAV_AFTER_EMBEDDING=0` or `RETAIN_COMPRESSED_DEMO_ONLY=0` to keep the
extracted WAVs or the decompressed demo.

Earlier versions of `scan` left the WAVs of every player of the demo in
`data/wav/<demo name>/`. Delete those directories if you do not need them.

Do not copy this directory into an issue, test fixture, release archive, or Git
commit. Delete data when the purpose and retention period end. Voice embeddings
are not anonymous merely because the source WAV was removed, and the clips are
recordings of real people.

Earlier versions kept a logged-in FACEIT browser profile in
`data/faceit-browser/`. Nothing uses it any more; delete it if it exists, since
it can still contain session cookies.

## Threshold evaluation

Use review-first manifests rather than assuming account IDs equal real-world
identity:

```bash
../.venv/bin/python cli.py generate-pairs --output eval/pairs/local.csv
# Review labels/subject IDs/splits outside Git, then:
../.venv/bin/python cli.py tune --manifest eval/pairs/local.csv --split development
../.venv/bin/python cli.py tune --manifest eval/pairs/local.csv \
  --split test --operating-threshold <locked_threshold>
```

Read [eval/DATASET.md](eval/DATASET.md) before collecting data. Keep speakers
disjoint between tuning and test sets; correlated clips can make apparent error
rates look unrealistically good. `vad-impact` can compare raw and Silero-VAD
scores on an authorized local pair set.

## Architecture

| Path | Purpose |
|---|---|
| `cli.py` | Typer entry point |
| `config.py` | Environment parsing, paths, thresholds, and retention |
| `core/extractor.py` | Verified `csgove` wrapper and filename parsing |
| `core/audio.py` | Decode, mono/16 kHz conversion, and optional VAD |
| `core/embedder.py` | Lazy CPU ECAPA loading and bounded windows |
| `core/setup_check.py` | What is missing on this machine, and user errors |
| `core/store.py` | SQLite schema, migrations, transactions, and opt-out |
| `core/compare.py` | Comparison of two players chosen in two demos |
| `core/decision_limits.py` | Limits between same, unclear, and different |
| `core/linking.py` | Stricter verification, matching, and clustering |
| `core/pipeline.py` | Extraction/embedding/storage orchestration and cleanup |
| `eval/` | Reviewable manifests and local threshold analysis |

## Troubleshooting

The web app shows one plain sentence per problem; the technical cause is in the
server log. `GET /api/health` returns `voice_problem`, a sentence when something
is missing on this machine (Python packages, `csgove`, `ffmpeg`, `zstd`) and
`null` otherwise. Uploads are refused with the same sentence.

- **Model unavailable/offline error:** run once with `HF_HUB_OFFLINE=0` or use
  `PREDOWNLOAD_MODEL=1 ./setup.sh` at the repository root.
- **No matches:** confirm with `players` that this player and at least one other
  have embeddings.
- **No player was embedded:** the ingest result gives a status per player, such as
  `skipped_short` or `skipped_opted_out`.
- **`csgove` fails:** confirm Linux x86_64, re-run root setup, and check that the
  downloaded binary and neighboring shared libraries exist in `bin/`.
- **Audio decode fails:** install `ffmpeg` and ensure the demo actually contains
  voice data; Valve matchmaking demos may omit it.
- **CLI verdict stays inconclusive:** this is expected for thin or conflicting
  evidence. Add independent demos; do not weaken safeguards to force a result.

Project code is AGPL-3.0-only. The separately downloaded `csgove` executable is
MIT-licensed and is not committed to this repository.
