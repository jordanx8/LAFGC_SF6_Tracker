"""Temporary reachability check for CFN's JSON endpoints (task 1 of
scrape-via-buckler-json-api). Prints only status codes and counts.

    SESSION_COOKIES='[...]' python scripts/buckler_api_check.py <short_id>
    python scripts/buckler_api_check.py <short_id> --cookies-file session_cookies.json
"""
import json
import os
import re
import sys

import requests

BASE = "https://www.streetfighter.com/6/buckler"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.S)


def main():
    sid = sys.argv[1]
    if "--cookies-file" in sys.argv:
        with open(sys.argv[sys.argv.index("--cookies-file") + 1], encoding="utf-8") as f:
            cookies = json.load(f)
    else:
        cookies = json.loads(os.environ["SESSION_COOKIES"])

    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    for c in cookies:
        s.cookies.set(c["name"], c["value"], domain=c.get("domain", ""), path=c.get("path", "/"))

    ok = True
    r = s.get(f"{BASE}/en/profile/{sid}/play", allow_redirects=False, timeout=20)
    m = NEXT_DATA_RE.search(r.text) if r.status_code == 200 else None
    print(f"profile html: HTTP {r.status_code}, __NEXT_DATA__ found: {bool(m)}")
    if not m:
        sys.exit(1)
    build_id = json.loads(m.group(1))["buildId"]

    r = s.get(f"{BASE}/_next/data/{build_id}/en/profile/{sid}/play.json",
              params={"sid": sid}, allow_redirects=False, timeout=20)
    props = (r.json().get("pageProps") or {}) if r.status_code == 200 else {}
    season = (props.get("play") or {}).get("current_season_id")
    redirect = props.get("__N_REDIRECT")
    print(f"play.json: HTTP {r.status_code}, current_season_id={season}, redirect={'yes' if redirect else 'no'}")
    ok &= r.status_code == 200 and season is not None and not redirect

    for path, peak in (("leagueinfo", False), ("highest/master_rating_info", True)):
        r = s.post(f"{BASE}/api/profile/play/act/{path}", allow_redirects=False, timeout=20,
                   json={"targetShortId": int(sid), "targetSeasonId": season, "locale": "en", "peak": peak})
        chars = []
        if r.status_code == 200:
            resp = (r.json() or {}).get("response") or {}
            chars = resp.get("character_league_infos") or []
        print(f"act/{path}: HTTP {r.status_code}, characters={len(chars)}")
        ok &= r.status_code == 200 and bool(chars)

    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
