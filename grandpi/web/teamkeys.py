"""Pit wall keys: each team has its own secret link, so a friend outside the home network can run
their team (tyres, planned stops, pit now) and nobody else's. At home no key is needed.

Keys live in team_keys.json in the data folder (kept across updates); Settings shows them, at home only,
and can reset one. Wrong keys are rate limited per visitor and overall.
"""
from __future__ import annotations

import hmac
import json
import secrets
import threading
import time

from ..sim.entities import user_data_dir

FAIL_WINDOW_S = 900
FAIL_PER_VISITOR = 10
FAIL_TOTAL = 100

_lock = threading.Lock()
_fails: dict[str, list[float]] = {}


def _path():
    return user_data_dir() / "team_keys.json"


def _load() -> dict[str, str]:
    try:
        data = json.loads(_path().read_text())
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(keys: dict[str, str]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(keys, indent=1))
    tmp.chmod(0o600)
    tmp.replace(p)


def all_keys(team_ids) -> dict[str, str]:
    """Every team's key, making any that are missing."""
    with _lock:
        keys = _load()
        missing = [t for t in team_ids if t not in keys]
        for t in missing:
            keys[t] = secrets.token_urlsafe(12)
        if missing:
            _save(keys)
        return keys


def reset(team_id: str) -> str:
    with _lock:
        keys = _load()
        keys[team_id] = secrets.token_urlsafe(12)
        _save(keys)
        return keys[team_id]


def blocked(visitor: str) -> bool:
    now = time.monotonic()
    with _lock:
        for v in list(_fails):
            _fails[v] = [t for t in _fails[v] if now - t < FAIL_WINDOW_S]
            if not _fails[v]:
                del _fails[v]
        return len(_fails.get(visitor, ())) >= FAIL_PER_VISITOR or \
            sum(len(v) for v in _fails.values()) >= FAIL_TOTAL


def check(team_id: str, key: str, visitor: str) -> bool:
    """Is this the team's key? Wrong guesses count against the visitor (and all visitors together)."""
    if blocked(visitor):
        return False
    good = _load().get(team_id)
    if good and key and hmac.compare_digest(good.encode(), str(key).encode()):
        return True
    with _lock:
        _fails.setdefault(visitor, []).append(time.monotonic())
    return False
