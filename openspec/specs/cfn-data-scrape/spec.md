# cfn-data-scrape Specification

## Purpose

Collects each tracked player's per-character League Points, current Master Rate and highest Master Rate from CFN, by phase, and keeps the site's `phase_N.json` data files up to date without losing previously collected data.

## Requirements

### Requirement: Player selection
The scraper SHALL scrape the comma-separated player IDs given as its first command-line argument. When no IDs are given, it SHALL scrape every ID in `sf6-tracker/src/data/players.json`, expanding players whose `id` is a list into each of their IDs.

#### Scenario: IDs given on the command line
- **WHEN** the scraper runs with `1234567890,0987654321`
- **THEN** only those two player IDs are scraped

#### Scenario: Player with several accounts
- **GIVEN** a `players.json` entry whose `id` is a list of two IDs
- **WHEN** the scraper runs with no IDs
- **THEN** both IDs are scraped as separate players

### Requirement: Phase selection
The scraper SHALL scrape the phase CFN currently reports as active unless `--phase` is given. `--phase N` SHALL scrape phase N when it is between 1 and the highest phase CFN offers. `--phase all` SHALL scrape every phase from 1 to that highest phase. An out-of-range or non-numeric value SHALL fall back to the current phase.

#### Scenario: Default phase
- **WHEN** the scraper runs without `--phase` while CFN reports phase 14 as current
- **THEN** only phase 14 is scraped and written to `phase_14.json`

#### Scenario: All phases
- **WHEN** the scraper runs with `--phase all` and CFN offers phases 1 to 14
- **THEN** phases 1 through 14 are each scraped and written to their own file

#### Scenario: Out-of-range phase
- **WHEN** the scraper runs with `--phase 99`
- **THEN** it warns and scrapes the current phase instead

### Requirement: Per-player data
For each player and phase, the scraper SHALL record `username`, `platform` (the absolute CFN platform icon URL), and the lists `lp`, `current_mr` and `highest_mr`. Each list entry SHALL be `{"name": <uppercase character name as CFN displays it>, "lp"|"mr": <integer>}`. Characters without a value for that list SHALL be omitted.

#### Scenario: Character with LP but no MR
- **GIVEN** a player whose Ken has league points but has not reached Master in the phase
- **WHEN** that player is scraped
- **THEN** `lp` contains an entry for `KEN` and neither `current_mr` nor `highest_mr` contains `KEN`

#### Scenario: Platform icon
- **WHEN** a PlayStation player is scraped
- **THEN** `platform` is `https://www.streetfighter.com/6/buckler/assets/images/common/icon_playstation.png`

#### Scenario: Output matches the existing format
- **WHEN** a player is scraped with the new scraper and with the previous browser-based scraper for the same phase at the same moment
- **THEN** both produce the same `username`, `platform`, `lp`, `current_mr` and `highest_mr` values

### Requirement: Merging with existing data
When `phase_N.json` already exists, the scraper SHALL merge the new results into it. Players not scraped in this run SHALL be kept unchanged. For a scraped player, an empty new list SHALL keep the existing list, and a missing username or platform SHALL keep the existing value.

#### Scenario: Partial scrape keeps other players
- **GIVEN** `phase_14.json` holds 80 players
- **WHEN** the scraper runs for one player ID
- **THEN** the file still holds the other 79 players unchanged

#### Scenario: Empty result does not erase data
- **GIVEN** a player has `lp` entries in `phase_14.json`
- **WHEN** a scrape returns an empty `lp` list for that player
- **THEN** the existing `lp` entries are kept

### Requirement: Highest MR never decreases
When merging `highest_mr`, the scraper SHALL keep, for each character, the larger of the existing and newly scraped values, and SHALL keep characters that are absent from the new result.

#### Scenario: Lower value scraped
- **GIVEN** `highest_mr` for `AKUMA` is 1623 in the file
- **WHEN** a scrape returns 1610 for `AKUMA`
- **THEN** the file keeps 1623

#### Scenario: Higher value scraped
- **GIVEN** `highest_mr` for `AKUMA` is 1623 in the file
- **WHEN** a scrape returns 1650 for `AKUMA`
- **THEN** the file records 1650

### Requirement: Output file
For each scraped phase, the scraper SHALL write `sf6-tracker/src/data/phase_N.json` as `{"last_updated": <ISO 8601 time in America/Chicago>, "players": {<player id>: <player data>}}`.

#### Scenario: File written after a phase
- **WHEN** the scraper finishes phase 14
- **THEN** `phase_14.json` has a `last_updated` timestamp with the America/Chicago offset and a `players` object keyed by player ID

### Requirement: Single-player failures are isolated
When data for one player cannot be fetched for reasons other than an expired session, the scraper SHALL log the player ID and reason, skip that player, keep their existing data, and continue with the remaining players.

#### Scenario: One profile unavailable
- **GIVEN** one of 81 player IDs returns an error from CFN
- **WHEN** the scraper runs
- **THEN** the other 80 players are scraped and written, and the failing player's existing data is unchanged

### Requirement: Expired session is reported
When CFN rejects the session cookies, the scraper SHALL stop, print a message saying the cookies must be refreshed, exit with a non-zero status, and SHALL NOT write the phase file for the run in progress.

#### Scenario: Cookies expired
- **GIVEN** `SESSION_COOKIES` holds expired cookies
- **WHEN** the scraper runs
- **THEN** it exits non-zero with a message to refresh cookies, and no `phase_N.json` file is modified

#### Scenario: No cookies
- **WHEN** the scraper runs without `SESSION_COOKIES` set
- **THEN** it exits non-zero with a message that no cookies were found

### Requirement: No browser required for scraping
The scraper SHALL collect data with HTTP requests using the session cookies, and SHALL NOT require Chrome or ChromeDriver to run.

#### Scenario: Runner without Chrome
- **GIVEN** a GitHub Actions runner with Python and the project requirements but no Chrome or ChromeDriver installed
- **WHEN** the scraper runs with valid cookies
- **THEN** it completes and writes the phase file

### Requirement: Bounded request rate
The scraper SHALL send at most a configurable number of concurrent requests to CFN, defaulting to 4 or fewer.

#### Scenario: Default concurrency
- **WHEN** the scraper runs with no concurrency setting
- **THEN** no more than 4 requests to CFN are in flight at once

### Requirement: Scheduled run duration
A scrape of the current phase for every tracked player SHALL complete within 5 minutes on a GitHub Actions runner, for up to 100 player IDs.

#### Scenario: Full scheduled scrape
- **GIVEN** 81 tracked player IDs and valid cookies
- **WHEN** the scheduled workflow runs the scraper for the current phase
- **THEN** the scrape step finishes in under 5 minutes

### Requirement: Failed scrape fails the workflow run
When the scraper fails after all of its retry attempts in the Scrape CFN Data workflow, the workflow run SHALL end with a failed status and SHALL log a message saying the session cookies may need refreshing with the desktop cookie updater.

#### Scenario: Expired cookies on a scheduled run
- **GIVEN** `SESSION_COOKIES` holds expired cookies
- **WHEN** the scheduled Scrape CFN Data workflow runs
- **THEN** the run ends with a failed status, its log says to refresh cookies with the desktop cookie updater, and no `phase_N.json` file is committed

#### Scenario: Successful scrape
- **GIVEN** `SESSION_COOKIES` holds valid cookies
- **WHEN** the Scrape CFN Data workflow runs
- **THEN** the run ends with a successful status, and any changed `phase_N.json` files are committed and summarized as before

### Requirement: No automated cookie refresh in CI
GitHub Actions workflows SHALL NOT attempt to log in to Capcom or refresh `SESSION_COOKIES`. The `SESSION_COOKIES` secret SHALL be updated only by the desktop cookie updater, and a failed scrape SHALL NOT trigger a cookie refresh or a second scrape in the same run.

#### Scenario: Scrape fails
- **WHEN** the scraper step of the Scrape CFN Data workflow fails
- **THEN** no cookie-refresh job or retry-scrape job runs in that workflow run

#### Scenario: Available workflows
- **WHEN** the repository's GitHub Actions workflows are listed
- **THEN** none of them runs `scripts/refresh_cookies.py` or uses `CAPCOM_USERNAME` or `CAPCOM_PASSWORD`
