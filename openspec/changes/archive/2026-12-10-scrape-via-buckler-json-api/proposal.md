# Proposal

## Why

A scheduled scrape of 81 profile IDs takes about 21 minutes, around 15 s per profile. That time goes into driving headless Chrome through each profile: one page load, two tab switches, three dropdown fetches, fixed sleeps, and about 180 WebDriver round trips to read DOM text. It also breaks whenever Capcom redeploys the site, because it depends on hashed CSS class names like `league_point_lp__viByb`. The companion sf6_tracker desktop app already reads the same per-phase LP, current MR and highest MR for arbitrary player IDs over plain HTTP. That shows the scraper can skip the browser entirely.

## What Changes

- Replace Selenium page scraping in `scripts/scrape_cfn.py` with HTTP calls to CFN's (Buckler's) JSON endpoints:
  - the profile `play` page data: username, platform, current phase
  - the `act` API's `leagueinfo` (LP and current MR) and `highest/master_rating_info` (highest MR) for each phase
- Detect the current phase and the highest available phase from the API instead of reading the Phase dropdown.
- Detect an expired session explicitly (401/403, a redirect to login, or a login redirect in the page data) and exit with a clear message. Today the failure shows up only as "league points tab not found".
- Fetch several profiles at once, with a small configurable limit, so a full run finishes in about a minute.
- Keep the command-line interface (`[player_ids] [--phase N|all]`) and the `phase_N.json` output format exactly as they are. The merge rules stay too: empty results keep existing data, and highest MR never decreases.
- Keep Selenium only for `scripts/refresh_cookies.py`. Logging in still needs a real browser.
- Remove the Chrome/ChromeDriver setup from the scrape steps of `scrape-cfn.yml` and `new-player-import.yml`. Keep it in the cookie-refresh jobs.

## Capabilities

### New Capabilities
- `cfn-data-scrape`: Collecting each tracked player's per-character LP, current MR and highest MR for one or more phases from CFN, and merging the results into the site's `phase_N.json` data files.

### Modified Capabilities
_None. There are no existing specs in this project._

## Impact

- **Code:** `scripts/scrape_cfn.py`, a rewrite of the fetching layer while the merge logic is kept; possibly a small new HTTP client module under `scripts/`.
- **Dependencies:** uses `requests` (already in `requirements.txt`) or adds `httpx`. Selenium stays for cookie refresh.
- **Workflows:** `.github/workflows/scrape-cfn.yml` and `new-player-import.yml` drop Chrome setup in their scrape jobs. Retry timeouts can shrink.
- **Data:** no format change to `sf6-tracker/src/data/phase_*.json`. `scripts/parse_json_changes.py` and the React app are unaffected.
- **Risk:** CFN's endpoints are undocumented and could treat a bare HTTP client on GitHub Actions' datacenter IPs differently from headless Chrome. This must be checked from Actions before the Selenium path is removed.
- **Docs:** the README's scraping section and tech stack mention Selenium/ChromeDriver for scraping.
