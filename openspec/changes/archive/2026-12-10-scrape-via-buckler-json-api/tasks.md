# Tasks

## 1. Reachability check (go / no-go)

- [x] 1.1 Add a temporary `workflow_dispatch` workflow (`.github/workflows/buckler-api-check.yml`) on a branch. It runs a short Python snippet with `SESSION_COOKIES` that resolves the build ID, then calls `play.json`, `act/leagueinfo` and `act/highest/master_rating_info` for one tracked player ID. It prints only HTTP status codes, `current_season_id` and the number of characters returned. Verify: the run log shows HTTP 200 for all three calls.
- [x] 1.2 In the same run, compare `current_season_id` with the phase the live CFN Phase dropdown defaults to (the current scraper's detected phase). Verify: they match. If not, update design decision 4 before continuing.
- [x] 1.3 Record the outcome in design.md (Risks). If any call is blocked or challenged, stop this change and switch to the in-browser optimizations noted there. Then delete the temporary workflow. Verify: the workflow file is gone and design.md states the result.

## 2. Buckler client

- [x] 2.1 Add `pytest` to a new `requirements-dev.txt` and create `tests/` with a `conftest.py`. Verify: `pytest` runs and collects zero tests without error.
- [x] 2.2 Implement `scripts/buckler_client.py`:
  - load cookies from the `SESSION_COOKIES` JSON with the `refresh_cookies.py` User-Agent
  - resolve the build ID from `__NEXT_DATA__`, re-resolving once on 404
  - `play(sid)`, `league_info(sid, phase)` and `highest_mr(sid, phase)`
  - send requests with redirects disabled and the timeouts and retries from design decision 7

  Verify: unit tests with mocked HTTP responses cover build-ID extraction, re-resolve on 404, a retry on 5xx and backoff on 429.
- [x] 2.3 Add session-expiry detection (401/403, redirect to a login or `/auth/` URL, `__N_REDIRECT` to login) raising a dedicated `SessionExpired` exception. Verify: a unit test for each of the three triggers raises `SessionExpired`, and a 404 raises a different error.
- [x] 2.4 Save sanitized sample responses (`play`, `leagueinfo`, `highest`) as fixtures under `tests/fixtures/`, with real names and IDs replaced. Verify: fixtures load in tests and contain no real fighter IDs or short IDs.

## 3. Mapping and merge

- [x] 3.1 Implement mapping from API responses to the player data shape (design decision 5): `character_alpha` names, LP filter (`is_played` and `>= 0`), MR filters (`> 0`), `fighter_id` username, platform icon map with `None` for unknown values. Verify: unit tests against the fixtures cover a character with LP but no MR, an unplayed character, and an unknown platform.
- [x] 3.2 Extract the existing merge logic from `scrape_cfn.py` into a pure function without changing behavior. Verify: unit tests cover partial scrapes keeping other players, empty lists keeping existing data, a missing username or platform keeping the existing value, and highest MR never decreasing while keeping characters absent from the new result.

## 4. New scraper

- [x] 4.1 Copy the current `scripts/scrape_cfn.py` to `scripts/scrape_cfn_selenium.py` unchanged, for parity runs and rollback. Verify: `python scripts/scrape_cfn_selenium.py <one id>` still runs locally with valid cookies.
- [x] 4.2 Rewrite `scripts/scrape_cfn.py` on the client. Keep the same CLI (`[ids] [--phase N|all]`) and `players.json` expansion. Detect the phase from `current_season_id`. Use a thread pool over players (`SCRAPE_CONCURRENCY`, default 4) with one session per thread and one `play` call per player across all phases. Write each `phase_N.json` once at the end, with the America/Chicago `last_updated`. Verify: unit tests with a fake client cover default, numeric, `all` and out-of-range phase arguments, and confirm at most N requests are in flight.
- [x] 4.3 Handle errors: skip and log per-player failures; on `SessionExpired`, print the refresh-cookies message and exit 1 without writing any file. Exit non-zero with a message when `SESSION_COOKIES` is missing. Verify: unit tests confirm a failing player leaves the others written, and an expired session leaves all `phase_N.json` files unmodified.
- [x] 4.4 Parity run: scrape the same 5–10 IDs for the current phase with `scrape_cfn_selenium.py` and the new `scrape_cfn.py`, into separate copies of the data directory, and diff. Record the `platform_name` values seen and finish the icon map (design Open Questions). Verify: player data is identical apart from values that changed live between the two runs, and the diff is noted in the PR description.

## 5. Workflows and docs

- [x] 5.1 In `scrape-cfn.yml` (`scrape` and `scrape_after_refresh`) and the scrape job of `new-player-import.yml`, remove the Chrome setup and version steps. Lower `timeout_seconds` to 600 and set `PYTHONUNBUFFERED=1`. Leave the `refresh_cookies` jobs unchanged. Verify: `workflow_dispatch` runs of both workflows succeed, and the scrape step of `scrape-cfn.yml` finishes in under 5 minutes for all players.
  - Result (2026-12-10, run 48448359449 on the branch): the scrape step passed on the first attempt. It scraped all 81 players in 51 s with no skipped players and no preserved-data warnings. The run's commit step then failed with add/add conflicts. That happens only when testing from a branch: the shallow checkout of the branch has no history shared with `main` for `git pull --rebase origin main`. Nothing was pushed. The commit path itself is unchanged and is covered by the post-merge scheduled runs (6.1). `new-player-import.yml` was not run, at the user's direction: there were no new players, so it would have stopped at its missing-IDs check.
- [x] 5.2 Update the README's scraping usage, setup and tech-stack sections: no Chrome needed for scraping, `SCRAPE_CONCURRENCY` documented, and Selenium noted as used only for cookie refresh. Verify: the documented commands run as written locally.

## 6. Integration check

- [ ] 6.1 After merge, watch 2–3 scheduled `scrape-cfn.yml` runs. Verify: each succeeds in under 5 minutes, and `parse_json_changes.py` output shows normal LP/MR updates with no players losing data.
- [x] 6.2 Force an expired-session run, for example a `workflow_dispatch` with a deliberately invalid cookie value in a test secret or a local run. Verify: the scraper exits 1 with the refresh message and no data files change.
- [ ] 6.3 Delete `scripts/scrape_cfn_selenium.py` once the scheduled runs are clean. Verify: no workflow or doc references it (`git grep scrape_cfn_selenium` returns nothing).
