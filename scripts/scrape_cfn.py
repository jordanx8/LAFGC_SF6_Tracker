"""Scrape LP and MR per character from CFN into sf6-tracker/src/data/phase_N.json.

Usage:
    python scripts/scrape_cfn.py [player_ids] [--phase PHASE]

    player_ids  comma-separated player IDs (default: every ID in players.json)
    --phase     a phase number or 'all' (default: the phase CFN reports as current)

Needs SESSION_COOKIES (the JSON cookie list the cookie updater saves). Uses CFN's JSON
endpoints over plain HTTP; no browser. SCRAPE_CONCURRENCY sets how many
players are fetched at once (default 4).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from buckler_client import BucklerClient, BucklerError, SessionExpired
from cfn_data import merge_players, player_record

DATA_DIR = "sf6-tracker/src/data"
DEFAULT_CONCURRENCY = 4


def load_cookies():
    """Load cookies from the SESSION_COOKIES environment variable (a GitHub secret)."""
    cookies_secret = os.getenv("SESSION_COOKIES")
    if not cookies_secret:
        return None
    try:
        cookies = json.loads(cookies_secret)
        print(f"Loaded {len(cookies)} cookies from SESSION_COOKIES")
        return cookies
    except Exception as e:
        print(f"Failed to load cookies from SESSION_COOKIES: {e}")
        return None


def load_player_ids(path=f"{DATA_DIR}/players.json"):
    """Load player IDs from players.json, expanding players with several IDs."""
    with open(path, "r", encoding="utf-8") as f:
        players = json.load(f)
    player_ids = []
    for player in players:
        player_id = player["id"]
        if isinstance(player_id, list):
            player_ids.extend(player_id)
        else:
            player_ids.append(player_id)
    return player_ids


def parse_arguments(argv=None):
    """Return (player_ids, phase_arg); phase_arg is None, 'all' or the raw --phase value."""
    player_ids = None
    phase_arg = None
    args = list(sys.argv[1:] if argv is None else argv)
    i = 0
    while i < len(args):
        if args[i] == "--phase":
            if i + 1 < len(args):
                phase_arg = args[i + 1]
                i += 2
            else:
                print("Warning: --phase requires a value")
                i += 1
        else:
            if player_ids is None:
                player_ids = args[i]
            i += 1

    if player_ids:
        ids = [pid.strip() for pid in player_ids.split(",") if pid.strip()]
        print(f"Using {len(ids)} player ID(s) from command-line: {', '.join(ids)}")
    else:
        ids = load_player_ids()
        print(f"Using all {len(ids)} player IDs from players.json")
    return ids, phase_arg


def resolve_phases(phase_arg, current_phase):
    """Phases to scrape. CFN only offers phases up to the current one."""
    if phase_arg is None:
        return [current_phase]
    if phase_arg.lower() == "all":
        return list(range(1, current_phase + 1))
    try:
        phase_num = int(phase_arg)
    except ValueError:
        print(f"Warning: Invalid phase '{phase_arg}', using detected current phase {current_phase}")
        return [current_phase]
    if 1 <= phase_num <= current_phase:
        return [phase_num]
    print(f"Warning: Phase {phase_num} out of range (1-{current_phase}), using detected current phase {current_phase}")
    return [current_phase]


def detect_current_phase(client, ids):
    """Current phase from the first player whose profile loads, plus that profile (reused later)."""
    for pid in ids:
        try:
            props = client.play(pid)
        except SessionExpired:
            raise
        except (BucklerError, requests.RequestException, ValueError) as e:
            print(f"Could not load profile {pid} to detect the phase: {e}")
            continue
        phase = (props.get("play") or {}).get("current_season_id")
        if isinstance(phase, int) and phase > 0:
            return phase, pid, props
    raise BucklerError("Could not detect the current phase from any player profile")


def scrape_player(client, pid, phases, play_props=None):
    """{phase: record} for one player. A phase that fails is left out; SessionExpired propagates."""
    try:
        props = play_props if play_props is not None else client.play(pid)
    except SessionExpired:
        raise
    except (BucklerError, requests.RequestException, ValueError) as e:
        print(f"[{pid}] Skipped: profile unavailable ({e})")
        return {}
    results = {}
    for phase in phases:
        try:
            record = player_record(props, client.league_info(pid, phase), client.highest_mr(pid, phase))
        except SessionExpired:
            raise
        except (BucklerError, requests.RequestException, ValueError) as e:
            print(f"[{pid}] Skipped phase {phase}: {e}")
            continue
        results[phase] = record
        print(f"[{pid}] Phase {phase}: {record['username']} - {len(record['lp'])} LP, "
              f"{len(record['current_mr'])} MR, {len(record['highest_mr'])} highest MR")
    return results


def scrape_all(client, ids, phases, concurrency, prefetched=None):
    """{phase: {pid: record}} for every player, fetching up to `concurrency` players at once."""
    prefetched = prefetched or {}
    by_player = {}
    lock = threading.Lock()

    def work(pid):
        result = scrape_player(client, pid, phases, prefetched.get(pid))
        with lock:
            by_player[pid] = result

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(work, pid) for pid in ids]
        done, pending = wait(futures, return_when=FIRST_EXCEPTION)
        for f in pending:
            f.cancel()
        for f in done:
            if f.exception():
                raise f.exception()

    # Keep players.json order so new players land in a stable order.
    return {phase: {pid: by_player[pid][phase] for pid in ids if phase in by_player.get(pid, {})}
            for phase in phases}


def write_phase(phase_number, all_results, data_dir=DATA_DIR):
    """Merge one phase's results into phase_N.json and write it."""
    output_file = os.path.join(data_dir, f"phase_{phase_number}.json")
    existing_data = {}
    if os.path.exists(output_file):
        try:
            with open(output_file, "r", encoding="utf-8") as f:
                existing_data = json.load(f).get("players", {})
            print(f"Loaded existing data for {len(existing_data)} players from phase_{phase_number}.json")
        except Exception as e:
            print(f"Warning: Could not load existing data: {e}")
            print("Will create new file instead")

    final_results = merge_players(existing_data, all_results)
    output_data = {
        "last_updated": datetime.now(ZoneInfo("America/Chicago")).isoformat(),
        "players": final_results,
    }
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=2)
    print(f"✓ Phase {phase_number} complete! Updated {len(all_results)} player(s) in phase_{phase_number}.json")


def run(ids, phase_arg, client, concurrency=DEFAULT_CONCURRENCY, data_dir=DATA_DIR):
    current_phase, first_pid, first_props = detect_current_phase(client, ids)
    print(f"Detected current phase: {current_phase}")
    phases = resolve_phases(phase_arg, current_phase)
    print(f"Scraping phase(s): {', '.join(map(str, phases))} for {len(ids)} player(s), "
          f"{concurrency} at a time\n")

    results = scrape_all(client, ids, phases, concurrency, prefetched={first_pid: first_props})

    # Only write once every player is done, so an expired session never leaves a partial file.
    for phase in phases:
        print(f"\n{'=' * 60}\nPHASE {phase}\n{'=' * 60}")
        write_phase(phase, results[phase], data_dir)

    print(f"\n{'=' * 60}")
    print("✓ ALL SCRAPING COMPLETE!")
    print(f"Scraped {len(ids)} player(s) across {len(phases)} phase(s)")
    print(f"{'=' * 60}")


def main(argv=None):
    # Windows consoles default to cp1252, which can't print the ✓/📈 markers.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ids, phase_arg = parse_arguments(argv)

    cookies = load_cookies()
    if not cookies:
        print("No cookies found. Set SESSION_COOKIES (run scripts/update_cookies.bat to create them).")
        return 1

    try:
        concurrency = int(os.getenv("SCRAPE_CONCURRENCY", DEFAULT_CONCURRENCY))
    except ValueError:
        concurrency = DEFAULT_CONCURRENCY

    client = BucklerClient(cookies)
    try:
        run(ids, phase_arg, client, concurrency)
    except SessionExpired:
        print("\n!!! AUTHENTICATION FAILED !!!")
        print("Your session cookies are no longer valid.")
        print("Run scripts/update_cookies.bat (the cookie updater) to refresh SESSION_COOKIES.")
        print("No data files were changed.")
        return 1
    except BucklerError as e:
        print(f"\nScrape failed: {e}")
        print("No data files were changed.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
