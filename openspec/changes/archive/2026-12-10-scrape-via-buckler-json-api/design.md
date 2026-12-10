# Design

## Context

See proposal.md (Why) for the motivation and specs/cfn-data-scrape/spec.md for the required behavior.

The current scraper (`scripts/scrape_cfn.py`) restores `SESSION_COOKIES` into headless Chrome. For each player and phase, it loads `/6/buckler/profile/<id>/play`, switches the LP and MR tabs, and sets the Phase and MR-mode dropdowns. Then it reads DOM text. Each dropdown change makes the page call CFN's own JSON API. This design calls that API directly.

The endpoints are known to work because the companion sf6_tracker desktop app (`backend/sf6_tracker/buckler/client.py`) uses them for any player's short ID, including opponents:

| Data | Endpoint | Request |
|---|---|---|
| username, platform, current phase | `GET /6/buckler/_next/data/<buildId>/en/profile/<sid>/play.json?sid=<sid>` | `pageProps.fighter_banner_info.personal_info`, `pageProps.play.current_season_id` |
| LP and current MR per character | `POST /6/buckler/api/profile/play/act/leagueinfo` | `{"targetShortId", "targetSeasonId", "locale": "en", "peak": false}` |
| Highest MR per character | `POST /6/buckler/api/profile/play/act/highest/master_rating_info` | `{"targetShortId", "targetSeasonId", "locale": "en", "peak": true}` |

Both `act` responses wrap a `character_league_infos` list. Each entry carries `character_alpha` (for example `"AKUMA"`, the uppercase name the site already stores), `is_played` and `league_info.{league_point, master_rating}`.

`buildId` changes on every CFN deploy and is embedded in each page's `<script id="__NEXT_DATA__">`.

Cookies come from `scripts/refresh_cookies.py` as a JSON list of Selenium cookie dicts (`name`, `value`, `domain`, `path`, ...). That script logs in with a fixed Chrome 120 Windows User-Agent.

## Goals / Non-Goals

**Goals:**
- Run the scrape step with only Python and `requirements.txt`; no browser.
- Produce byte-for-byte the same player data shape as today, so the React app and `parse_json_changes.py` need no change.
- Make failures specific: expired session vs. one bad player vs. CFN down.

**Non-Goals:**
- Replacing the browser login in `refresh_cookies.py` or `cookie_updater.pyw`.
- Collecting new fields such as win rates, battle counts or rank tiers. The API offers them, but the site doesn't use them.
- Sharing code with the sf6_tracker repo as a package dependency.

## Decisions

### 1. Call the `act` API the dropdowns use, not page HTML
The `act` endpoints take the phase as a parameter and return all characters in one response. That gives 2 requests per player per phase instead of a page render plus three UI interactions.
- *Alternative:* parse `__NEXT_DATA__` from the profile HTML. It only covers the default (current) phase and has no highest-MR data, so phase selection would still need the API.
- *Alternative:* drop `play.json` and get username and platform elsewhere. `play.json` is one cheap request and also gives `current_season_id`, so keep it, but only once per player, not once per phase.

### 2. Port a small client into this repo instead of importing sf6_tracker
Write a minimal module (`scripts/buckler_client.py`) modelled on sf6_tracker's `BucklerClient`. It needs build-ID resolution with a single re-resolve on 404, a `play()` call, the two `act` POSTs, and session-expiry detection. Use `requests`, which is already a dependency.
- *Alternative:* add the sf6_tracker backend as a dependency. It's a desktop app package that pulls in FastAPI, pywebview and others, and it has its own release cycle. Too heavy for about 150 lines of client code.
- *Alternative:* `httpx` as in sf6_tracker. It works, but `requests` is already installed, and nothing here needs async or HTTP/2.

### 3. Concurrency: a thread pool over players, one HTTP session per thread
Use `concurrent.futures.ThreadPoolExecutor` with `SCRAPE_CONCURRENCY` workers (default 4). Each worker handles a whole player: `play` once, then both `act` calls for every requested phase. That keeps a player's requests together and makes the default `--phase all` backfill (14 phases) cost one `play` call per player. Each thread gets its own `requests.Session` (via `threading.local`) loaded with the same cookies, because a `requests.Session` is not guaranteed to be thread-safe.
- *Alternative:* asyncio + httpx. It would be faster at high concurrency, but this run is deliberately capped at 4, so threads are simpler.
- *Alternative:* parallelize across phases rather than players. Players are the larger dimension in the normal scheduled run (81 players, 1 phase).

Results are collected per phase in memory. Each `phase_N.json` is merged and written once after all players finish, as today.

### 4. Phase detection from `current_season_id`
Read `play.current_season_id` from the first player's `play.json`. It is the current phase, and also the highest one, because CFN's Phase dropdown offers only phases up to the current one. `--phase all` means `1..current`. This keeps the existing assumption, also made by sf6_tracker, that CFN's season ID equals the phase number. The first task confirms it against the live dropdown.

### 5. Mapping API values to the existing output
- `name` = `character_alpha`. Each list is ordered by value, highest first, with ties by `character_sort`. That is the profile page's display order, so the first run doesn't reorder existing files.
- `lp`: include when `league_point >= 0`. CFN uses `-1` for a character not ranked in the phase, which the page shows as `---`. Live data showed `is_played` is `true` even for those characters, so it is not used.
- `current_mr`: include when `master_rating > 0`.
- `highest_mr`: from the `peak: true` response, include when `master_rating > 0`.
- `username` = `personal_info.fighter_id`. This matched the stored username for every sampled player.
- `platform` = `…/assets/images/common/icon_<platform_tool_name>.png`. Sampling showed `platform_tool_name` is `playstation` for PlayStation players and `cross` for crossplay PC/Xbox players (`platform_id` 4, 5 and 9). That reproduces both icon URLs in the data today with no lookup table. A missing or malformed value yields `None`, which the merge already treats as "keep existing".

These thresholds are checked by the parity task (decision 8). They are not taken as given.

**Parity result (2026-12-10):** the same 6 players (4 with the most characters, 2 with no MR, all crossplay) were scraped for phase 14 by `scrape_cfn_selenium.py` and the new scraper side by side. After switching to value-descending order, `username`, `platform`, `lp`, `current_mr` and `highest_mr` were identical for all 6. The Selenium run took about 103 s and the HTTP run 8 s.

### 6. Session-expiry detection
Treat these as an expired session and raise a dedicated exception:
- HTTP 401/403
- a redirect to a login or `/auth/` URL (requests sent with `allow_redirects=False`)
- `__N_REDIRECT` pointing at login in `play.json`

The main loop catches it, prints the existing "refresh cookies" message, and exits 1 before writing any file. The workflow's `refresh_cookies` job is already triggered by a scrape failure, so no workflow logic changes.

Any other per-player error (404 for a bad ID, unexpected JSON, timeouts after retry) is logged and the player is skipped.

### 7. Retries and politeness
Each request gets a 20 s timeout. Retry once on connection errors, timeouts and 5xx. On HTTP 429, back off (honor `Retry-After` if present, else 10 s) and retry up to 3 times. Send the same Chrome User-Agent that `refresh_cookies.py` used to log in, so requests look like the session that owns the cookies.

### 8. Keep merge logic unchanged, but extract it
Move the existing merge block (empty-list preservation, highest-MR max) into a pure function so it can be unit tested. It moves without changing behavior.

### 9. Workflow changes
- In `scrape-cfn.yml` (`scrape` and `scrape_after_refresh` jobs) and the scrape job of `new-player-import.yml`, remove `browser-actions/setup-chrome` and the version display step.
- Lower the retry `timeout_seconds` from 1800 to 600.
- Set `PYTHONUNBUFFERED=1` so log timestamps are real.
- Leave the `refresh_cookies` jobs as they are.

## Risks / Trade-offs

- **[Risk] CFN or its CDN blocks or challenges non-browser clients from GitHub Actions' datacenter IPs.** → First task: a throwaway `workflow_dispatch` check that makes one `play` call and one `leagueinfo` call from Actions with the real secret. If it is blocked, stop and keep Selenium. The fallback in that case is the in-browser optimizations: one `execute_script` per list and skipping no-op dropdown selections.
  - **Result (2026-12-10, Actions run 48446612877): PASS.** Plain `requests` with the Chrome 120 User-Agent and the `SESSION_COOKIES` secret got HTTP 200 from the profile page (with `__NEXT_DATA__`), `play.json` (`current_season_id=14`, no login redirect), `act/leagueinfo` (33 characters) and `act/highest/master_rating_info` (33 characters). There was no challenge or block. The same check passed locally. `current_season_id=14` matches the Selenium scraper's dropdown detection ("current phase: 14, highest available: 14"), confirming decision 4.
- **[Risk] Undocumented endpoints change shape or path.** → Parse defensively; one bad player is skipped, not fatal. Build-ID re-resolution handles redeploys. A parity run against the current scraper confirms the mapping before cut-over.
- **[Risk] Faster, concurrent requests look abusive and get the account flagged.** → Cap concurrency at 4 by default, back off on 429, and add no per-request jitter tuning beyond that. Total requests per scheduled run (about 81 × 3 = 243) are fewer than the browser run makes today, since the browser also loads page assets.
- **[Risk] Season ID ≠ phase number in a future CFN change.** → The first task checks `current_season_id` against the live Phase dropdown. If they diverge, the mapping is one function to update.
- **[Trade-off] Loss of "what the page shows" fidelity.** The DOM was by definition what users see; the API could disagree in edge cases, such as how `---` is decided. The parity run is the guard.

## Migration Plan

1. Run the Actions reachability check (task 1). Go or no-go.
2. Implement the client and new scraper next to the old one. Keep the Selenium version as `scripts/scrape_cfn_selenium.py` until parity is confirmed.
3. Parity: scrape the same 5–10 IDs for the current phase with both versions into a temp directory and diff. Fix mapping until identical, apart from expected live drift.
4. Swap: the new code becomes `scripts/scrape_cfn.py`. Update workflows and README.
5. Watch 2–3 scheduled runs. Then delete `scrape_cfn_selenium.py`.

Rollback: revert the swap commit. The workflows would need Chrome setup back, which is in the same revert.

## Open Questions

_None. The platform icon question was answered by sampling live data (decision 5)._
