"""Turn CFN API payloads into the site's player records, and merge them into
existing phase data. Pure functions: no I/O."""

from __future__ import annotations

from typing import Any

ICON_URL = "https://www.streetfighter.com/6/buckler/assets/images/common/icon_{}.png"


def _int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _values(entries: list[dict], field: str, key: str, minimum: int) -> list[dict]:
    found = []
    for e in entries or []:
        name = e.get("character_alpha")
        value = _int((e.get("league_info") or {}).get(field))
        if name and value is not None and value >= minimum:
            found.append((value, e.get("character_sort", 9999), {"name": name, key: value}))
    # CFN's profile page lists characters by value, highest first.
    found.sort(key=lambda t: (-t[0], t[1]))
    return [item for _, _, item in found]


def lp_list(league_infos: list[dict]) -> list[dict]:
    """Characters with league points; CFN uses -1 for a character not ranked in the phase."""
    return _values(league_infos, "league_point", "lp", 0)


def current_mr_list(league_infos: list[dict]) -> list[dict]:
    """Characters with a Master Rate; 0 means the character is not in Master."""
    return _values(league_infos, "master_rating", "mr", 1)


def highest_mr_list(highest_infos: list[dict]) -> list[dict]:
    return _values(highest_infos, "master_rating", "mr", 1)


def username(play_props: dict) -> str | None:
    personal = ((play_props or {}).get("fighter_banner_info") or {}).get("personal_info") or {}
    name = personal.get("fighter_id")
    return name.strip() if isinstance(name, str) and name.strip() else None


def platform_icon(play_props: dict) -> str | None:
    personal = ((play_props or {}).get("fighter_banner_info") or {}).get("personal_info") or {}
    tool = personal.get("platform_tool_name")
    return ICON_URL.format(tool) if isinstance(tool, str) and tool.isidentifier() else None


def player_record(play_props: dict, league_infos: list[dict], highest_infos: list[dict]) -> dict:
    return {
        "username": username(play_props),
        "platform": platform_icon(play_props),
        "lp": lp_list(league_infos),
        "current_mr": current_mr_list(league_infos),
        "highest_mr": highest_mr_list(highest_infos),
    }


def merge_players(existing_data: dict, all_results: dict, log=print) -> dict:
    """Merge newly scraped players into a phase's existing ``players`` object.

    Moved unchanged from scrape_cfn.py: players not scraped are kept; empty new
    lists and missing username/platform keep existing values; highest MR keeps
    the larger value per character and never drops a character.
    """
    if not existing_data:
        return all_results

    log(f"\nMerging {len(all_results)} scraped player(s) with existing data...")
    for pid, new_data in all_results.items():
        if pid not in existing_data:
            existing_data[pid] = new_data
            continue

        existing_player = existing_data[pid]
        merged_player = {
            "username": new_data.get("username") or existing_player.get("username"),
            "platform": new_data.get("platform") or existing_player.get("platform"),
            "lp": new_data.get("lp") if new_data.get("lp") else existing_player.get("lp", []),
            "current_mr": (new_data.get("current_mr") if new_data.get("current_mr")
                           else existing_player.get("current_mr", [])),
        }

        new_highest = new_data.get("highest_mr", [])
        existing_highest = existing_player.get("highest_mr", [])
        if new_highest and existing_highest:
            merged_highest = {}
            for char_data in existing_highest:
                char_name = char_data.get("name")
                if char_name:
                    merged_highest[char_name] = char_data.get("mr", 0)
            updated_chars = []
            for char_data in new_highest:
                char_name = char_data.get("name")
                new_mr = char_data.get("mr", 0)
                if char_name:
                    existing_mr = merged_highest.get(char_name, 0)
                    if new_mr > existing_mr:
                        merged_highest[char_name] = new_mr
                        updated_chars.append(f"{char_name}({existing_mr}→{new_mr})")
                    elif new_mr == existing_mr:
                        merged_highest[char_name] = new_mr
            merged_player["highest_mr"] = [{"name": name, "mr": mr} for name, mr in merged_highest.items()]
            if updated_chars:
                log(f"  📈 {pid}: Updated highest_mr for {', '.join(updated_chars)}")
        elif new_highest:
            merged_player["highest_mr"] = new_highest
        else:
            merged_player["highest_mr"] = existing_highest

        existing_data[pid] = merged_player

        preserved = []
        if not new_data.get("lp") and existing_player.get("lp"):
            preserved.append("lp")
        if not new_data.get("current_mr") and existing_player.get("current_mr"):
            preserved.append("current_mr")
        if not new_highest and existing_highest:
            preserved.append("highest_mr")
        if preserved:
            log(f"  ⚠️  {pid}: Preserved existing data for {', '.join(preserved)} (new scrape was empty)")

    return existing_data
