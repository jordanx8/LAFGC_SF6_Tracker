# Tasks

Prerequisite: finish and archive `scrape-via-buckler-json-api` first, since it also edits `scrape-cfn.yml` and defines the `cfn-data-scrape` capability.

## 1. Remove cookie refresh from Scrape CFN Data

- [x] 1.1 In `.github/workflows/scrape-cfn.yml`, delete the `refresh_cookies` and `scrape_after_refresh` jobs. Leave the `scrape` job, the workflow triggers, `permissions` and `env` unchanged. Verify: `git grep -n -e refresh_cookies -e scrape_after_refresh -e CAPCOM_ .github/workflows/scrape-cfn.yml` returns nothing, and `git diff` shows no change to the `scrape` job.
- [x] 1.2 In `final_status`, change `needs` to `[scrape]` and replace the status-decision script. It prints the initial scrape outcome (`needs.scrape.outputs.scrape_status`), exits 0 on `success`, and otherwise prints that the scrape failed and the session cookies may need refreshing with the desktop cookie updater (`scripts/update_cookies.bat`), then exits 1. Keep every other `final_status` step (checkout, commit-flag download, parser, step summary, artifact upload) as it is. Verify: `actionlint .github/workflows/scrape-cfn.yml` reports no errors.

## 2. Remove the standalone refresh workflow

- [x] 2.1 Delete `.github/workflows/refresh-cookies.yml`. Keep `scripts/refresh_cookies.py`. Verify: `git grep -n -e refresh_cookies.py -e CAPCOM_ .github/` returns nothing.

## 3. Docs

- [x] 3.1 In the README's GitHub Actions Setup section, remove `CAPCOM_USERNAME` and `CAPCOM_PASSWORD` from the secrets list, and add a note that a failed Scrape CFN Data run usually means the cookies have expired, with the fix being to run the desktop cookie updater and then re-run the workflow. Verify: `git grep -n CAPCOM_ README.md` returns nothing, and the note links to the Setup Authentication steps.

## 4. Verify on GitHub

- [ ] 4.1 After merging, run Scrape CFN Data manually (`workflow_dispatch`) with valid cookies. Verify: the run is green, only the `scrape` and `final_status` jobs appear, and the step summary and Discord post work as before.
- [ ] 4.2 Confirm the failure path without touching the real secret: on a throwaway branch, set the scrape step's `SESSION_COOKIES` env to `'[]'`, dispatch the workflow on that branch, then delete the branch. Verify: the run ends red, its log has the refresh-cookies message, no refresh or retry job runs, and no data commit is made.

## Workflow follow-up

- Delete the `CAPCOM_USERNAME` and `CAPCOM_PASSWORD` secrets in the repository settings once 4.1 passes.
- In `dependabot-safety-net`'s proposal, update the line "Scrape, import, deploy and refresh workflows are unchanged" to reflect that the refresh workflow is gone.
- Archive this change once the verification tasks pass.
