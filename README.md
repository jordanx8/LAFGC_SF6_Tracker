# LAFGC Street Fighter 6 CFN Tracker

A web application that tracks Street Fighter 6 player statistics from the Capcom Fighters Network (CFN) for Louisiana's playerbase. Automatically scrapes and displays League Points (LP) and Master Rate (MR) data across all competitive phases.

See it live here: https://jordanx8.github.io/LAFGC_SF6_Tracker/

## Features

- Track LP and MR for all characters across multiple players
- View historical data from all competitive phases, auto-detecting the current phase as new ones start
- Filter by character, search by name, or view mains only
- Automated updates every 12 hours via GitHub Actions

## Quick Start

### Prerequisites
- Node.js 18+
- Python 3.11+
- Google Chrome (only for the cookie updater)

### Installation

```bash
# Clone and install dependencies
git clone https://github.com/yourusername/CFN_Scraper.git
cd CFN_Scraper
pip install -r requirements.txt

# Run frontend
cd sf6-tracker
npm install
npm run dev
```

## Adding Players to the Tracker

### Step 1: Find Your CFN Player ID

1. Go to [Street Fighter 6 Buckler](https://www.streetfighter.com/6/buckler/)
2. Search for your Fighter ID
3. Click your profile and look at the URL: `https://www.streetfighter.com/6/buckler/profile/1234567890/play`
4. Your Player ID is the number after `/profile/` (e.g., `1234567890`)

### Step 2: Edit players.json

Open `sf6-tracker/src/data/players.json` and add your entry:

**Single account:**
```json
{"name": "YourName", "id": "1234567890"}
```

**Multiple accounts:**
```json
{"name": "YourName", "id": ["1234567890", "0987654321"]}
```

**Complete example:**
```json
[
    {"name": "FroggyAirplane", "id": "4000629934"},
    {"name": "ReTr0", "id": "4092075827"},
    {"name": "YourName", "id": "1234567890"}
]
```
### Step 3: Submit Changes

**Option A: Pull Request**
```bash
git checkout -b add-player-yourname
# Edit players.json
git commit -m "Add player: YourName"
git push origin add-player-yourname
# Open PR on GitHub
```

**Option B: Open an Issue**
- Create a GitHub issue with your Player ID and display name
- A maintainer will add you

**Option C: Just Contact Me**
- Send me a message ([@FroggyAirplane](https://discord.com/users/FroggyAirplane)) and I'll add you.

## Manual Scraping

### Setup Authentication

Capcom's login page now has a Cloudflare check, so the automated
`refresh_cookies.py` login no longer works. Use the desktop cookie updater instead
(Windows, needs Google Chrome and the [GitHub CLI](https://cli.github.com/) signed in with `gh auth login`):

1. Double-click `scripts/update_cookies.bat` (or run `pyw scripts/cookie_updater.pyw`).
2. Click **Start** and log in to Buckler's Boot Camp in the Chrome window that opens.
3. When Buckler loads, the app saves `session_cookies.json` and updates the
   `SESSION_COOKIES` repository secret for you.

The session lasts about 30 days, so run it roughly once a month.

### Scraping Commands

The scraper calls CFN's JSON endpoints directly; it doesn't need a browser.
It reads the cookies from the `SESSION_COOKIES` environment variable. Locally,
load them from the file the cookie updater saves:

```powershell
$env:SESSION_COOKIES = Get-Content session_cookies.json -Raw
```

```bash
# Scrape all players (latest phase)
python scripts/scrape_cfn.py

# Scrape specific players
python scripts/scrape_cfn.py 1234567890,0987654321

# Scrape specific phase
python scripts/scrape_cfn.py --phase 11

# Scrape all phases
python scripts/scrape_cfn.py --phase all
```

`SCRAPE_CONCURRENCY` sets how many players are fetched at once (default 4).
A full scrape of every player takes about a minute. If the cookies have
expired, the scraper exits with an error and leaves the data files unchanged.

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## GitHub Actions Setup

Add these secrets to your repository (Settings → Secrets):

- `SESSION_COOKIES` - CFN session cookies (JSON)
- `GH_TOKEN` - GitHub token with `repo` and `workflow` permissions

GitHub Actions doesn't refresh the cookies. If a Scrape CFN Data run fails, the
cookies have usually expired: refresh them with the desktop cookie updater (see
[Setup Authentication](#setup-authentication)), then re-run the workflow.

## Tech Stack

- **Frontend:** React 19, Vite
- **Scraping:** Python, `requests` against CFN's JSON endpoints (Selenium only for cookie refresh)
- **Automation:** GitHub Actions

## Project Structure

```
CFN_Scraper/
├── scripts/                  # Python scripts
│   ├── scrape_cfn.py         # Main scraper
│   ├── buckler_client.py     # HTTP client for CFN's JSON endpoints
│   ├── cfn_data.py           # API -> phase data mapping and merge
│   ├── cookie_updater.pyw    # Desktop app: log in, push cookies to GitHub
│   ├── refresh_cookies.py    # Old automated login (blocked by Cloudflare)
│   └── parse_json_changes.py # Discord change notifications
├── sf6-tracker/              # React frontend
│   └── src/data/
│       ├── players.json      # Player IDs (edit this!)
│       └── phase_*.json      # Scraped data
├── tests/                    # pytest suite
├── requirements.txt
└── .github/workflows/        # Automation
```

## Contact

**Issues?** Contact [@FroggyAirplane](https://discord.com/users/FroggyAirplane)

**Louisiana FGC:**
- [Discord](https://discord.gg/MeXsRzt5R)
- [Twitter](https://x.com/LAFGCTV)
- [YouTube](https://youtube.com/@lafgctv2096)
