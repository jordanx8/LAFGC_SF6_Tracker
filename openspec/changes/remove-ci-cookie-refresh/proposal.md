# Proposal

## Why

Cloudflare now blocks the automated Capcom login in `scripts/refresh_cookies.py`, so cookie refresh in GitHub Actions can no longer succeed. Cookies are now refreshed by hand with the desktop cookie updater (`scripts/cookie_updater.pyw`), which pushes the `SESSION_COOKIES` secret itself. The refresh jobs left in CI now only use up runner time: up to 5 attempts with a 30-minute wait between them, on every failed scheduled scrape. They also keep the run green when the scrape fails, so nothing signals that the cookies have expired.

## What Changes

- Remove the `refresh_cookies` and `scrape_after_refresh` jobs from `.github/workflows/scrape-cfn.yml`.
- `final_status` depends only on `scrape`. When the scraper step fails (`needs.scrape.outputs.scrape_status == 'failure'`), the run fails with a message telling you to refresh cookies with the desktop cookie updater. GitHub's failed-run notification becomes the signal to run the updater. Today the run ends green in this case because the scrape step uses `continue-on-error`.
- `final_status` keeps everything else: parsing changes only when a commit was made, the step summary, the summary artifacts and the Discord post.
- Delete `.github/workflows/refresh-cookies.yml`, the manual workflow that runs the same login script.
- No change to the `scrape` job, `new-player-import.yml`, `deploy.yml`, `ci.yml`, the scraper, or the desktop cookie updater. `scripts/refresh_cookies.py` stays in the repo. It is no longer called from CI, and the `dependabot-safety-net` change plans a test for its secret-encryption function.

## Capabilities

### New Capabilities
_None._

### Modified Capabilities
- `cfn-data-scrape`: the scheduled scrape no longer tries to refresh cookies and retry on its own. A failed scrape makes the workflow run fail. (This capability is defined by the in-progress `scrape-via-buckler-json-api` change and is not yet in `openspec/specs/`.)

## Impact

- **Workflows:** `.github/workflows/scrape-cfn.yml` is edited and `.github/workflows/refresh-cookies.yml` is deleted.
- **Behavior:** a scheduled or manual scrape that fails, for example on expired cookies, now ends red instead of green, and nothing retries it. To recover, run the desktop cookie updater, then re-run Scrape CFN Data or wait for the next scheduled run.
- **Secrets:** `CAPCOM_USERNAME` and `CAPCOM_PASSWORD` are no longer used by any workflow. Removing them from the repository settings is a manual step after merging. `GH_TOKEN`, `SESSION_COOKIES` and `DISCORD_WEBHOOK_URL` are still used.
- **Docs:** in the README's GitHub Actions Setup section, `CAPCOM_USERNAME` and `CAPCOM_PASSWORD` come off the secrets list, and a note says that a failed Scrape CFN Data run usually means the cookies need refreshing with the desktop updater.
- **Other changes:** this replaces the "leave the `refresh_cookies` jobs unchanged" decision in `scrape-via-buckler-json-api` (design and task 5.1). Finish and archive that change first, since both edit `scrape-cfn.yml`. In `dependabot-safety-net`, the line "Scrape, import, deploy and refresh workflows are unchanged" no longer applies to the refresh workflow, and its `actionlint` job will check one less workflow file.
