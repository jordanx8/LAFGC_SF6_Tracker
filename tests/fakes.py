"""Scripted stand-ins for requests.Session used by the client tests."""

from __future__ import annotations

import json
from collections import defaultdict, deque


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=None, headers=None):
        self.status_code = status_code
        self._body = body
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")
        self.headers = headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no JSON body")
        return self._body


class _Cookies:
    def __init__(self):
        self.items = []

    def set(self, name, value, domain="", path="/"):
        self.items.append((name, value, domain, path))


class FakeSession:
    """Answers requests from per-(method, url fragment) queues; records every call.

    Routes are matched by the longest URL fragment contained in the request URL.
    A queue's last response repeats once the queue is drained.
    """

    def __init__(self):
        self.headers = {}
        self.cookies = _Cookies()
        self.routes = defaultdict(deque)
        self.calls = []

    def add(self, method, fragment, *responses):
        self.routes[(method, fragment)].extend(responses)
        return self

    def _answer(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        matches = [k for k in self.routes if k[0] == method and k[1] in url]
        if not matches:
            raise AssertionError(f"unexpected {method} {url}")
        q = self.routes[max(matches, key=lambda k: len(k[1]))]
        item = q.popleft() if len(q) > 1 else q[0]
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, url, **kwargs):
        return self._answer("get", url, **kwargs)

    def post(self, url, **kwargs):
        return self._answer("post", url, **kwargs)


def next_data_html(build_id="build-1"):
    payload = json.dumps({"buildId": build_id, "props": {}})
    return f'<html><script id="__NEXT_DATA__" type="application/json">{payload}</script></html>'
