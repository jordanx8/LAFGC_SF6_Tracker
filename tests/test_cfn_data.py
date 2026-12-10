import copy
import json

import pytest

import cfn_data as cd
from conftest import FIXTURES


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def play():
    return load("play.json")


@pytest.fixture
def league():
    return load("leagueinfo.json")["response"]["character_league_infos"]


@pytest.fixture
def highest():
    return load("highest.json")["response"]["character_league_infos"]


# ---------------------------------------------------------------- mapping

def test_fixtures_load(play, league, highest):
    assert play["play"]["current_season_id"] == 14
    assert len(league) > 20 and len(highest) > 20


def test_lp_skips_unranked_and_keeps_zero(league):
    lp = cd.lp_list(league)
    names = [e["name"] for e in lp]
    assert {"name": "AKUMA", "lp": 25000} in lp
    assert {"name": "KEN", "lp": 9000} in lp
    assert {"name": "MARISA", "lp": 0} in lp
    assert "RYU" not in names  # league_point -1


def test_character_with_lp_but_no_mr(league, highest):
    assert "KEN" in [e["name"] for e in cd.lp_list(league)]
    assert "KEN" not in [e["name"] for e in cd.current_mr_list(league)]
    assert "KEN" not in [e["name"] for e in cd.highest_mr_list(highest)]


def test_mr_lists(league, highest):
    assert cd.current_mr_list(league) == [{"name": "AKUMA", "mr": 1600}]
    assert cd.highest_mr_list(highest) == [{"name": "AKUMA", "mr": 1650}]


def test_lists_follow_cfn_display_order():
    # Highest value first, like the profile page; ties by CFN's character order.
    entries = [
        {"character_alpha": "A", "character_sort": 1, "league_info": {"league_point": 5, "master_rating": 1500}},
        {"character_alpha": "B", "character_sort": 3, "league_info": {"league_point": 9, "master_rating": 1500}},
        {"character_alpha": "C", "character_sort": 2, "league_info": {"league_point": 5, "master_rating": 1700}},
    ]
    assert [e["name"] for e in cd.lp_list(entries)] == ["B", "A", "C"]
    assert [e["name"] for e in cd.current_mr_list(entries)] == ["C", "A", "B"]


def test_username_and_platform(play):
    assert cd.username(play) == "TestFighter"
    assert cd.platform_icon(play) == (
        "https://www.streetfighter.com/6/buckler/assets/images/common/icon_playstation.png")


def test_cross_platform_icon():
    props = {"fighter_banner_info": {"personal_info": {"platform_tool_name": "cross"}}}
    assert cd.platform_icon(props).endswith("/icon_cross.png")


@pytest.mark.parametrize("tool", [None, "", 5, "../evil"])
def test_unknown_platform_is_none(tool):
    props = {"fighter_banner_info": {"personal_info": {"platform_tool_name": tool}}}
    assert cd.platform_icon(props) is None


def test_missing_banner_gives_none():
    assert cd.username({}) is None
    assert cd.platform_icon({}) is None


def test_player_record_shape(play, league, highest):
    rec = cd.player_record(play, league, highest)
    assert set(rec) == {"username", "platform", "lp", "current_mr", "highest_mr"}


# ---------------------------------------------------------------- merge

def player(lp=None, cur=None, hi=None, username="U", platform="P"):
    return {"username": username, "platform": platform, "lp": lp or [], "current_mr": cur or [],
            "highest_mr": hi or []}


def test_merge_with_no_existing_data_returns_new():
    new = {"1": player(lp=[{"name": "KEN", "lp": 5}])}
    assert cd.merge_players({}, new, log=lambda m: None) is new


def test_partial_scrape_keeps_other_players():
    existing = {str(i): player(lp=[{"name": "KEN", "lp": i}]) for i in range(80)}
    before = copy.deepcopy(existing)
    merged = cd.merge_players(existing, {"5": player(lp=[{"name": "KEN", "lp": 999}])}, log=lambda m: None)
    assert len(merged) == 80
    assert merged["5"]["lp"] == [{"name": "KEN", "lp": 999}]
    assert all(merged[k] == before[k] for k in before if k != "5")


def test_new_player_is_added():
    merged = cd.merge_players({"1": player()}, {"2": player(username="New")}, log=lambda m: None)
    assert merged["2"]["username"] == "New"


def test_empty_lists_keep_existing():
    existing = {"1": player(lp=[{"name": "KEN", "lp": 5}], cur=[{"name": "KEN", "mr": 1500}],
                            hi=[{"name": "KEN", "mr": 1600}])}
    merged = cd.merge_players(copy.deepcopy(existing), {"1": player()}, log=lambda m: None)
    assert merged["1"]["lp"] == existing["1"]["lp"]
    assert merged["1"]["current_mr"] == existing["1"]["current_mr"]
    assert merged["1"]["highest_mr"] == existing["1"]["highest_mr"]


def test_missing_username_and_platform_keep_existing():
    merged = cd.merge_players({"1": player(username="Old", platform="icon")},
                              {"1": player(username=None, platform=None)}, log=lambda m: None)
    assert merged["1"]["username"] == "Old"
    assert merged["1"]["platform"] == "icon"


def test_highest_mr_never_decreases():
    merged = cd.merge_players({"1": player(hi=[{"name": "AKUMA", "mr": 1623}])},
                              {"1": player(hi=[{"name": "AKUMA", "mr": 1610}])}, log=lambda m: None)
    assert merged["1"]["highest_mr"] == [{"name": "AKUMA", "mr": 1623}]


def test_highest_mr_increases():
    merged = cd.merge_players({"1": player(hi=[{"name": "AKUMA", "mr": 1623}])},
                              {"1": player(hi=[{"name": "AKUMA", "mr": 1650}])}, log=lambda m: None)
    assert merged["1"]["highest_mr"] == [{"name": "AKUMA", "mr": 1650}]


def test_highest_mr_keeps_characters_absent_from_new_result():
    merged = cd.merge_players({"1": player(hi=[{"name": "AKUMA", "mr": 1623}, {"name": "KEN", "mr": 1500}])},
                              {"1": player(hi=[{"name": "AKUMA", "mr": 1630}])}, log=lambda m: None)
    assert merged["1"]["highest_mr"] == [{"name": "AKUMA", "mr": 1630}, {"name": "KEN", "mr": 1500}]
