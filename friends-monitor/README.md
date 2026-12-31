# FACEIT Friends Monitor

> Use only for lawful, authorized monitoring. Friendship data can identify or
> profile people; minimize retention and do not publish automated accusations.

Helps answer one question: **a player got banned, which account are they using
now?** Some of their friends will add the new account. So you watch those
friends, and an account that several of them add after the ban is a suspect.

It polls the public friends list of FACEIT accounts, keeps the history, and can
alert on Discord when it finds a suspect or when a friend is **added or removed**.

No login, no API key, no browser automation. FACEIT's friends endpoint is
public per profile — we just hit it and diff against the last snapshot.

## Ban cases

Cases are created in the web app. A case holds the banned player, the day of the
ban, and 1 to 30 accounts to watch (usually friends of the banned player).

1. **Creating a case** stores the banned player's current friends, to leave them
   out later. If their list is not readable, the IDs in their public profile are
   used instead. If there are none either, the case still works, but accounts
   that were already shared are only shown when they were created after the ban.
2. **A check** reads every watched list. An account that cannot be read gets an
   error message, keeps its last snapshot, and does not stop the others.
3. **Suspects** are computed from the snapshots. An account is a suspect when:
   - it was created on or after the day of the ban, or
   - at least two watched people were seen adding it after the ban, or
   - at least two watched people have it, and it is not an old friend of the
     banned player. This is how an account added before the case existed is found.

   The banned player, their old friends, the watched people, and friendships
   already seen before the ban never count.

The most likely suspects come first. Accounts that look new (one of the first two
rules) are above those that are only shared, because friends usually have other
friends in common. Then come the number of watched people who have the account,
whether it was created after the ban, and the most recent date.

What the results cannot say:

- FACEIT friend lists contain **no dates**. For a friendship that already existed
  at the first check, the app says so instead of inventing a date. For the others,
  the date is that of the check that saw it, not of the addition itself.
- The creation date takes one more request per account, so it is only read for
  plausible suspects, at most 20 per check, and then kept. Until then it is
  unknown. An account that a single watched person already had at the first check
  is not looked up.
- A suspect is a lead, never proof. A friend in common can be a coincidence.

The automatic checks of the web app cover the accounts of every case and those of
`config.json`, each one once. Discord gets one sentence when a suspect is new or
stronger (one more person, or a creation date after the ban). Accounts that are
only watched in a case do not send an alert for each friend added or removed.
The command line below only checks `config.json`.

Deleting a case removes its watch list, old friends and dismissed suspects. The
friend history of the accounts stays in `faceit.db`, as when an account is removed
from `config.json`.

## How it works

- **Endpoint:** `GET https://www.faceit.com/api/friends/v1/users/{USER_ID}/friends?limit=100`
  - Cursor-paginated (`?cursor=<next_cursor>` while `has_more` is true).
  - `limit` max is 100.
  - An incomplete answer (no friends list, a missing cursor, or more than 50
    pages) counts as a failed check. The stored snapshot stays as it is, so
    friends missing from a partial list are never reported as removed.
  - No auth. Cloudflare blocks the default Python User-Agent, so the script
    sends browser-like headers.
- **Nickname → GUID:** `GET https://www.faceit.com/api/users/v1/nicknames/{nickname}`
  (no auth, case-sensitive) resolves whatever identifier you put in config —
  no DevTools needed.
- **Player profile:** the same answer, or `GET
  https://www.faceit.com/api/users/v1/users/{USER_ID}` by GUID, also gives the
  avatar, country, SteamID and account creation date.
- **Run model:** the standalone script is one-shot. The unified web app embeds
  its own scheduler (five minutes by default); the CLI can still be invoked by
  cron or Task Scheduler when used on its own.
- **Storage:** SQLite (`faceit.db`) holds explicit per-account seed state, the
  last friend snapshot (with stable `first_seen` timestamps), and an `event`
  log of every real add/remove detected after seeding.
  Existing databases are migrated automatically: seed additions are removed
  from event history and recoverable original `first_seen` values are restored.
  Each account is saved in its own short transaction, after the download.
- **Alerts:** Discord webhook + `events.log`. Alerts go out after the change is
  saved. If Discord cannot be reached, the failure is logged and the alert is
  **not** sent again, but the change stays in the event history.

## Files

| File | Purpose |
|---|---|
| `faceit_friends.py` | The script: FACEIT requests, snapshots, alerts |
| `ban_cases.py` | Ban cases and their suspects, used by the web app |
| `friends_overlap.py` | Friends shared by two accounts, used by the web app |
| `config.example.json` | Template config (committed) |
| `config.json` | Your accounts, webhook, settings (auto-fallback; gitignored) |
| `faceit.db` | SQLite snapshots + event history (auto-created) |
| `events.log` | Append-only human-readable log (auto-created) |

## Quick start

```bash
# 1. Copy the template and set your accounts + webhook + discord_ping:
cp config.example.json config.json
# 2. Run it once to seed (no alerts on first run):
python faceit_friends.py
```

The script auto-falls back to `config.example.json` if `config.json` is missing, so
it works out of the box even before you configure anything (logs only, no alerts).

No dependencies — pure Python standard library. Python 3.10+ (uses `X | Y` type hints).

## Usage

```bash
python faceit_friends.py             # check all accounts (one-shot)
python faceit_friends.py --force-alerts   # also alert on the seed run
python faceit_friends.py --reseed    # wipe all snapshots, re-seed (no alerts)
```

## config.json

```json
{
  "discord_webhook": "https://discord.com/api/webhooks/.../...",
  "discord_ping": "<@123456789>",
  "accounts": [
    { "faceit": "ExamplePlayer", "label": "primary_account" },
    { "guid": "00000000-0000-4000-8000-000000000000", "label": "secondary_account" }
  ]
}
```

- **Identifying an account** — put the **exact FACEIT nickname** (case-sensitive),
  a **profile URL** (`https://www.faceit.com/en/players/<nickname>`), or a
  **GUID** in the `faceit` or `guid` field. The script resolves it to the GUID
  automatically (via
  `GET https://www.faceit.com/api/users/v1/nicknames/<nickname>`, no auth) and
  writes the resolved GUID back to `config.json`. Skip that write-back with
  `--no-save`. The free-form `label` is display-only and never used for
  resolution (a label like "broken" could match a real player's nickname).
  - Nickname lookup is **case-sensitive**: `ExamplePlayer` and `exampleplayer`
    may resolve differently.
    does not. Copy the name exactly as it appears on the profile.
  - Unknown nickname → `404 err_nf0`; the account is skipped with a ⚠️ alert
    while the rest keep running.
- **`label`** — friendly name shown in alerts/logs.
- **`discord_ping`** — a Discord mention. **Discord pings by numeric user ID,
  not username**, so `<@your_username>` won't actually ping. To get your real ID:
  Discord Settings → Advanced → enable **Developer Mode**, then right-click
  your own name → **Copy User ID**. Use `<@your_id_here>`. Leave empty for no ping.

## Schedule it (recommended: every 5 minutes)

### Windows — Task Scheduler

1. Open **Task Scheduler** → **Create Task**.
2. **General:** name it `FACEIT Friends Monitor`, check **Run whether user is
   logged on or not**.
3. **Triggers → New:** Begin **On a schedule**, **Daily**, repeat every
   `5 minutes` for **Indefinitely**.
4. **Actions → New:**
   - Program: `python` (or full path, e.g. `C:\Python312\python.exe`)
   - Arguments: `faceit_friends.py`
   - Start in: `C:\path\to\repo\friends-monitor`
5. **Conditions:** uncheck "Start only if on AC power".
6. **Settings:** check "Run as soon as possible after a missed start" (so a
   missed tick still fires).

### Linux/macOS — cron

```cron
*/5 * * * * cd /path/to/dir && /usr/bin/python3 faceit_friends.py >> events.log 2>&1
```

## Querying history

```bash
# All add/remove events for an account
sqlite3 faceit.db "SELECT ts, kind, nickname FROM event WHERE account_lbl='primary_account' ORDER BY ts DESC LIMIT 20"

# Everyone currently friends with an account
sqlite3 faceit.db "SELECT nickname FROM snapshot WHERE account_id='00000000-0000-4000-8000-000000000000' ORDER BY nickname"
```

## Troubleshooting

- **`HTTP 403 ... Error 1010`**: Cloudflare bot block. The script already sends
  a browser User-Agent to avoid this; if it returns, the UA string in
  `faceit_friends.py` (`BROWSER_HEADERS`) may need updating to a newer Chrome.
- **`HTTP 404 err_nf0`**: an account identifier is wrong (unknown nickname or
  deleted account) — nicknames are case-sensitive, so check exact spelling.
  The script skips that account with a ⚠️ alert and keeps monitoring the rest.
- **No Discord ping but message arrives**: your `discord_ping` is a username,
  not a `<@numeric_id>`. See config section above.
- **First run sends no alerts or add events**: by design — the first successful
  run seeds the snapshot baseline. Use `--force-alerts` to send a seed summary,
  or just wait for real changes. A failed fetch does not seed the account.
