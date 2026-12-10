"""Plain-HTTP access to CFN (Buckler), used by scrape_cfn.py.

Buckler is a Next.js site. Profile page data lives at
``/6/buckler/_next/data/<buildId>/en/profile/<sid>/play.json``; ``buildId``
changes on every CFN deploy, so it is read from a page's ``__NEXT_DATA__``
and re-read once whenever a data URL returns 404. Per-phase character data
comes from the same ``act`` API the profile page's Phase and MR dropdowns
call.

Modelled on sf6_tracker's BucklerClient.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import requests

ORIGIN = "https://www.streetfighter.com"
BASE = f"{ORIGIN}/6/buckler"
# The User-Agent refresh_cookies.py logs in with, so requests look like the
# browser session that owns the cookies.
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.S)

TIMEOUT = 20.0
RETRIES_TRANSIENT = 1          # extra tries after a connection error, timeout or 5xx
RETRIES_RATE_LIMIT = 3         # extra tries after HTTP 429
RATE_LIMIT_WAIT = 10.0         # seconds, when 429 has no usable Retry-After
TRANSIENT_WAIT = 2.0
REDIRECT_CODES = (301, 302, 303, 307, 308)


class BucklerError(Exception):
    pass


class SessionExpired(BucklerError):
    """CFN rejected the session cookies; they must be refreshed."""


class NotFound(BucklerError):
    pass


def extract_build_id(html: str) -> str:
    m = NEXT_DATA_RE.search(html or "")
    if not m:
        raise BucklerError("Could not find __NEXT_DATA__ on the CFN page.")
    try:
        return json.loads(m.group(1))["buildId"]
    except (ValueError, KeyError) as e:
        raise BucklerError("CFN page data has no buildId.") from e


def _is_login_url(url: str | None) -> bool:
    return bool(url) and ("login" in url or "/auth/" in url)


def _looks_logged_out(resp) -> bool:
    if resp.status_code in (401, 403):
        return True
    if resp.status_code in REDIRECT_CODES:
        return _is_login_url(resp.headers.get("location") or resp.headers.get("Location"))
    return False


def _retry_after(resp) -> float:
    value = resp.headers.get("Retry-After") or resp.headers.get("retry-after")
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return RATE_LIMIT_WAIT


class BucklerClient:
    """Thread-safe: each thread gets its own HTTP session with the same cookies."""

    def __init__(self, cookies: list[dict[str, Any]], *,
                 session_factory: Callable[[], Any] = requests.Session,
                 sleep: Callable[[float], None] = time.sleep):
        self._cookies = cookies or []
        self._session_factory = session_factory
        self._sleep = sleep
        self._local = threading.local()
        self._build_lock = threading.Lock()
        self.build_id: str | None = None

    # ------------------------------------------------------------------ http

    def _session(self):
        s = getattr(self._local, "session", None)
        if s is None:
            s = self._session_factory()
            s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
            for c in self._cookies:
                s.cookies.set(c["name"], c["value"], domain=c.get("domain", ""), path=c.get("path", "/"))
            self._local.session = s
        return s

    def _request(self, method: str, url: str, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        kwargs["allow_redirects"] = False
        transient_left, rate_left = RETRIES_TRANSIENT, RETRIES_RATE_LIMIT
        while True:
            try:
                resp = getattr(self._session(), method)(url, **kwargs)
            except (requests.ConnectionError, requests.Timeout) as e:
                if transient_left > 0:
                    transient_left -= 1
                    self._sleep(TRANSIENT_WAIT)
                    continue
                raise BucklerError(f"Request to {url} failed: {e}") from e
            if resp.status_code == 429 and rate_left > 0:
                rate_left -= 1
                self._sleep(_retry_after(resp))
                continue
            if resp.status_code >= 500 and transient_left > 0:
                transient_left -= 1
                self._sleep(TRANSIENT_WAIT)
                continue
            if _looks_logged_out(resp):
                raise SessionExpired("CFN rejected the session cookies.")
            return resp

    # ------------------------------------------------------------------ build id

    def resolve_build_id(self, short_id: str | int | None = None) -> str:
        url = f"{BASE}/en/profile/{short_id}" if short_id else f"{BASE}/en"
        resp = self._request("get", url)
        if resp.status_code != 200:
            raise BucklerError(f"CFN page returned HTTP {resp.status_code}.")
        self.build_id = extract_build_id(resp.text)
        return self.build_id

    def _ensure_build_id(self, short_id) -> str:
        with self._build_lock:
            if self.build_id is None:
                self.resolve_build_id(short_id)
            return self.build_id

    def _refresh_build_id(self, stale: str, short_id) -> str:
        with self._build_lock:
            if self.build_id == stale:   # another thread may already have refreshed it
                self.resolve_build_id(short_id)
            return self.build_id

    # ------------------------------------------------------------------ endpoints

    def next_data(self, page: str, params: dict[str, Any] | None = None, short_id=None) -> dict:
        """``pageProps`` of ``_next/data/<buildId>/en/<page>.json``, retrying once on a stale build id."""
        build_id = self._ensure_build_id(short_id)
        for attempt in (1, 2):
            resp = self._request("get", f"{BASE}/_next/data/{build_id}/en/{page}.json", params=params)
            if resp.status_code == 404 and attempt == 1:
                new_id = self._refresh_build_id(build_id, short_id)
                if new_id == build_id:
                    raise NotFound(f"CFN returned 404 for {page}.")
                build_id = new_id
                continue
            if resp.status_code == 404:
                raise NotFound(f"CFN returned 404 for {page}.")
            if resp.status_code != 200:
                raise BucklerError(f"CFN returned HTTP {resp.status_code} for {page}.")
            try:
                data = resp.json()
            except ValueError as e:
                raise BucklerError(f"CFN returned invalid JSON for {page}.") from e
            props = data.get("pageProps") or {}
            redirect = props.get("__N_REDIRECT") or data.get("__N_REDIRECT")
            if _is_login_url(redirect):
                raise SessionExpired("CFN redirected to login.")
            return props
        raise NotFound(page)  # pragma: no cover

    def play(self, short_id) -> dict:
        """Profile play page props: ``fighter_banner_info`` and ``play`` (incl. ``current_season_id``)."""
        return self.next_data(f"profile/{short_id}/play", {"sid": short_id}, short_id=short_id)

    def _act(self, path: str, body: dict[str, Any]) -> Any:
        resp = self._request("post", f"{BASE}/api/profile/play/act/{path}", json=body)
        if resp.status_code != 200:
            raise BucklerError(f"CFN act API returned HTTP {resp.status_code} for {path}.")
        try:
            return (resp.json() or {}).get("response")
        except ValueError as e:
            raise BucklerError(f"CFN act API returned invalid JSON for {path}.") from e

    @staticmethod
    def _characters(payload: Any) -> list[dict]:
        if isinstance(payload, dict):
            chars = payload.get("character_league_infos")
            if isinstance(chars, list):
                return [c for c in chars if isinstance(c, dict)]
        raise BucklerError("CFN act API response has no character_league_infos.")

    def league_info(self, short_id, phase: int) -> list[dict]:
        """Per-character LP and current MR for a phase."""
        return self._characters(self._act("leagueinfo", {
            "targetShortId": int(short_id), "targetSeasonId": int(phase), "locale": "en", "peak": False}))

    def highest_mr(self, short_id, phase: int) -> list[dict]:
        """Per-character highest MR for a phase."""
        return self._characters(self._act("highest/master_rating_info", {
            "targetShortId": int(short_id), "targetSeasonId": int(phase), "locale": "en", "peak": True}))
