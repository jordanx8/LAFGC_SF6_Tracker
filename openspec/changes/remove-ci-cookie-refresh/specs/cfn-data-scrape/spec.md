# Spec Delta

## ADDED Requirements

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
