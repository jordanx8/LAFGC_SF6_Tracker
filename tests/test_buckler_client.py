import pytest
import requests

import buckler_client as bc
from fakes import FakeResponse, FakeSession, next_data_html

SID = "1234567890"
PAGE = f"buckler/en/profile/{SID}"
PLAY_JSON = f"/en/profile/{SID}/play.json"
LEAGUE = "/act/leagueinfo"
HIGHEST = "/act/highest/master_rating_info"


def make_client(session, sleeps=None):
    return bc.BucklerClient([{"name": "buckler_id", "value": "x", "domain": ".streetfighter.com"}],
                            session_factory=lambda: session,
                            sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


def play_props(season=14):
    return {"pageProps": {"play": {"current_season_id": season}, "fighter_banner_info": {}}}


# ---------------------------------------------------------------- build id

def test_extract_build_id():
    assert bc.extract_build_id(next_data_html("abc123")) == "abc123"


def test_extract_build_id_missing():
    with pytest.raises(bc.BucklerError):
        bc.extract_build_id("<html>no data</html>")


def test_play_resolves_build_id_then_fetches_data():
    s = FakeSession().add("get", PAGE, FakeResponse(text=next_data_html("b1")))
    s.add("get", PLAY_JSON, FakeResponse(body=play_props()))
    client = make_client(s)
    props = client.play(SID)
    assert props["play"]["current_season_id"] == 14
    assert client.build_id == "b1"
    assert "/_next/data/b1/" in s.calls[-1][1]
    assert s.calls[-1][2]["allow_redirects"] is False


def test_stale_build_id_is_re_resolved_once_on_404():
    s = FakeSession()
    s.add("get", PAGE, FakeResponse(text=next_data_html("old")), FakeResponse(text=next_data_html("new")))
    s.add("get", f"/_next/data/old{PLAY_JSON}", FakeResponse(404))
    s.add("get", f"/_next/data/new{PLAY_JSON}", FakeResponse(body=play_props()))
    client = make_client(s)
    assert client.play(SID)["play"]["current_season_id"] == 14
    assert client.build_id == "new"


def test_404_with_unchanged_build_id_is_not_found():
    s = FakeSession().add("get", PAGE, FakeResponse(text=next_data_html("b1")))
    s.add("get", PLAY_JSON, FakeResponse(404))
    with pytest.raises(bc.NotFound):
        make_client(s).play(SID)


# ---------------------------------------------------------------- retries

def test_5xx_is_retried_once():
    sleeps = []
    s = FakeSession().add("post", LEAGUE, FakeResponse(502),
                          FakeResponse(body={"response": {"character_league_infos": [{"character_id": 1}]}}))
    assert make_client(s, sleeps).league_info(SID, 14) == [{"character_id": 1}]
    assert len(sleeps) == 1


def test_5xx_twice_fails():
    s = FakeSession().add("post", LEAGUE, FakeResponse(503), FakeResponse(503))
    with pytest.raises(bc.BucklerError):
        make_client(s).league_info(SID, 14)


def test_connection_error_is_retried_once():
    s = FakeSession().add("post", LEAGUE, requests.ConnectionError("boom"),
                          FakeResponse(body={"response": {"character_league_infos": []}}))
    assert make_client(s).league_info(SID, 14) == []


def test_429_backs_off_using_retry_after():
    sleeps = []
    s = FakeSession().add("post", HIGHEST,
                          FakeResponse(429, headers={"Retry-After": "3"}),
                          FakeResponse(429),
                          FakeResponse(body={"response": {"character_league_infos": []}}))
    assert make_client(s, sleeps).highest_mr(SID, 14) == []
    assert sleeps == [3.0, bc.RATE_LIMIT_WAIT]


def test_429_gives_up_after_three_retries():
    s = FakeSession().add("post", HIGHEST, FakeResponse(429))
    with pytest.raises(bc.BucklerError):
        make_client(s).highest_mr(SID, 14)
    assert len(s.calls) == 1 + bc.RETRIES_RATE_LIMIT


# ---------------------------------------------------------------- session expiry

@pytest.mark.parametrize("status", [401, 403])
def test_auth_status_is_session_expired(status):
    s = FakeSession().add("post", LEAGUE, FakeResponse(status))
    with pytest.raises(bc.SessionExpired):
        make_client(s).league_info(SID, 14)


def test_redirect_to_login_is_session_expired():
    s = FakeSession().add("get", PAGE, FakeResponse(302, headers={"location": "/6/buckler/auth/loginep?x=1"}))
    with pytest.raises(bc.SessionExpired):
        make_client(s).play(SID)


def test_next_redirect_to_login_is_session_expired():
    s = FakeSession().add("get", PAGE, FakeResponse(text=next_data_html()))
    s.add("get", PLAY_JSON, FakeResponse(body={"pageProps": {"__N_REDIRECT": "/6/buckler/auth/loginep"}}))
    with pytest.raises(bc.SessionExpired):
        make_client(s).play(SID)


def test_404_is_not_session_expired():
    s = FakeSession().add("post", LEAGUE, FakeResponse(404))
    with pytest.raises(bc.BucklerError) as e:
        make_client(s).league_info(SID, 14)
    assert not isinstance(e.value, bc.SessionExpired)


# ---------------------------------------------------------------- act requests

def test_act_request_bodies():
    s = FakeSession()
    s.add("post", LEAGUE, FakeResponse(body={"response": {"character_league_infos": []}}))
    s.add("post", HIGHEST, FakeResponse(body={"response": {"character_league_infos": []}}))
    client = make_client(s)
    client.league_info(SID, 12)
    client.highest_mr(SID, 12)
    assert s.calls[0][2]["json"] == {"targetShortId": int(SID), "targetSeasonId": 12, "locale": "en", "peak": False}
    assert s.calls[1][2]["json"]["peak"] is True


def test_act_response_without_characters_is_error():
    s = FakeSession().add("post", LEAGUE, FakeResponse(body={"response": None}))
    with pytest.raises(bc.BucklerError):
        make_client(s).league_info(SID, 14)


def test_cookies_and_user_agent_applied_to_session():
    s = FakeSession().add("post", LEAGUE, FakeResponse(body={"response": {"character_league_infos": []}}))
    make_client(s).league_info(SID, 14)
    assert s.headers["User-Agent"] == bc.USER_AGENT
    assert s.cookies.items == [("buckler_id", "x", ".streetfighter.com", "/")]
