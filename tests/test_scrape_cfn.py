import json
import threading
import time

import pytest

import scrape_cfn as sc
from buckler_client import BucklerError, SessionExpired
from conftest import FIXTURES


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


class FakeClient:
    """Serves the fixtures for every player; tracks concurrency and calls."""

    def __init__(self, current=14, fail_ids=(), expire_on=None, delay=0.0):
        self.current = current
        self.fail_ids = set(fail_ids)
        self.expire_on = expire_on
        self.delay = delay
        self.in_flight = 0
        self.max_in_flight = 0
        self.calls = []
        self._lock = threading.Lock()
        self._play = load("play.json")
        self._league = load("leagueinfo.json")["response"]["character_league_infos"]
        self._highest = load("highest.json")["response"]["character_league_infos"]

    def _call(self, name, pid, phase=None):
        with self._lock:
            self.calls.append((name, pid, phase))
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            time.sleep(self.delay)
            if pid == self.expire_on:
                raise SessionExpired("expired")
            if pid in self.fail_ids:
                raise BucklerError("CFN returned 404")
        finally:
            with self._lock:
                self.in_flight -= 1

    def play(self, pid):
        self._call("play", pid)
        props = json.loads(json.dumps(self._play))
        props["play"]["current_season_id"] = self.current
        props["fighter_banner_info"]["personal_info"]["fighter_id"] = f"Player{pid}"
        return props

    def league_info(self, pid, phase):
        self._call("league", pid, phase)
        return self._league

    def highest_mr(self, pid, phase):
        self._call("highest", pid, phase)
        return self._highest


def read_phase(data_dir, n):
    with open(data_dir / f"phase_{n}.json", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- arguments

def test_resolve_phases_default():
    assert sc.resolve_phases(None, 14) == [14]


def test_resolve_phases_number():
    assert sc.resolve_phases("11", 14) == [11]


def test_resolve_phases_all():
    assert sc.resolve_phases("all", 14) == list(range(1, 15))
    assert sc.resolve_phases("ALL", 3) == [1, 2, 3]


@pytest.mark.parametrize("arg", ["99", "0", "-1", "abc"])
def test_resolve_phases_out_of_range_falls_back(arg, capsys):
    assert sc.resolve_phases(arg, 14) == [14]
    assert "Warning" in capsys.readouterr().out


def test_parse_arguments_ids_and_phase():
    assert sc.parse_arguments(["111, 222", "--phase", "all"]) == (["111", "222"], "all")


def test_load_player_ids_expands_lists(tmp_path):
    p = tmp_path / "players.json"
    p.write_text(json.dumps([{"id": "1"}, {"id": ["2", "3"]}]), encoding="utf-8")
    assert sc.load_player_ids(str(p)) == ["1", "2", "3"]


# ---------------------------------------------------------------- run

def test_run_writes_current_phase(tmp_path):
    client = FakeClient()
    sc.run(["1", "2"], None, client, concurrency=2, data_dir=str(tmp_path))
    data = read_phase(tmp_path, 14)
    assert list(data["players"]) == ["1", "2"]
    p = data["players"]["1"]
    assert p["username"] == "Player1"
    assert p["platform"].endswith("/icon_playstation.png")
    assert {"name": "AKUMA", "lp": 25000} in p["lp"]
    assert p["current_mr"] == [{"name": "AKUMA", "mr": 1600}]
    assert p["highest_mr"] == [{"name": "AKUMA", "mr": 1650}]
    assert data["last_updated"].endswith(("-06:00", "-05:00"))


def test_play_fetched_once_per_player_across_phases(tmp_path):
    client = FakeClient(current=3)
    sc.run(["1", "2"], "all", client, concurrency=2, data_dir=str(tmp_path))
    assert sorted(c[1] for c in client.calls if c[0] == "play") == ["1", "2"]
    assert {c[2] for c in client.calls if c[0] == "league"} == {1, 2, 3}
    for n in (1, 2, 3):
        assert set(read_phase(tmp_path, n)["players"]) == {"1", "2"}


def test_concurrency_is_bounded(tmp_path):
    client = FakeClient(delay=0.01)
    sc.run([str(i) for i in range(20)], None, client, concurrency=3, data_dir=str(tmp_path))
    assert client.max_in_flight <= 3
    assert client.max_in_flight > 1  # actually concurrent


def test_failing_player_is_skipped_and_keeps_existing_data(tmp_path):
    existing = {"players": {"bad": {"username": "Kept", "platform": None, "lp": [{"name": "KEN", "lp": 1}],
                                    "current_mr": [], "highest_mr": []}}}
    (tmp_path / "phase_14.json").write_text(json.dumps(existing), encoding="utf-8")
    client = FakeClient(fail_ids={"bad"})
    sc.run(["1", "bad", "2"], None, client, concurrency=2, data_dir=str(tmp_path))
    players = read_phase(tmp_path, 14)["players"]
    assert players["bad"] == existing["players"]["bad"]
    assert players["1"]["username"] == "Player1" and players["2"]["username"] == "Player2"


def test_phase_detected_from_next_player_when_first_fails(tmp_path):
    client = FakeClient(fail_ids={"bad"})
    sc.run(["bad", "1"], None, client, concurrency=1, data_dir=str(tmp_path))
    assert list(read_phase(tmp_path, 14)["players"]) == ["1"]


def test_expired_session_writes_nothing(tmp_path):
    original = json.dumps({"last_updated": "x", "players": {"1": {"username": "Old"}}})
    (tmp_path / "phase_14.json").write_text(original, encoding="utf-8")
    client = FakeClient(expire_on="5")
    with pytest.raises(SessionExpired):
        sc.run([str(i) for i in range(10)], None, client, concurrency=3, data_dir=str(tmp_path))
    assert (tmp_path / "phase_14.json").read_text(encoding="utf-8") == original
    assert [p.name for p in tmp_path.iterdir()] == ["phase_14.json"]


def test_main_expired_session_exits_1(monkeypatch, capsys):
    monkeypatch.setenv("SESSION_COOKIES", json.dumps([{"name": "a", "value": "b"}]))
    monkeypatch.setattr(sc, "BucklerClient", lambda cookies: FakeClient(expire_on="1"))
    monkeypatch.setattr(sc, "write_phase", lambda *a, **k: pytest.fail("must not write"))
    assert sc.main(["1"]) == 1
    assert "update_cookies.bat" in capsys.readouterr().out


def test_main_without_cookies_exits_1(monkeypatch, capsys):
    monkeypatch.delenv("SESSION_COOKIES", raising=False)
    assert sc.main(["1"]) == 1
    assert "No cookies found" in capsys.readouterr().out


def test_main_success_exits_0(monkeypatch):
    monkeypatch.setenv("SESSION_COOKIES", json.dumps([{"name": "a", "value": "b"}]))
    monkeypatch.setattr(sc, "BucklerClient", lambda cookies: FakeClient())
    written = []
    monkeypatch.setattr(sc, "write_phase", lambda phase, results, data_dir=None: written.append((phase, set(results))))
    assert sc.main(["1,2"]) == 0
    assert written == [(14, {"1", "2"})]
