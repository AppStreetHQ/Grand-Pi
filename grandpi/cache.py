"""Disk cache for slow per-track results (speed profiles, racing line, label spots).

The Pi Zero takes many seconds to work these out, and they only change when the track file or
the code that computes them changes, so both are part of the key: edit either and the entry is
simply recomputed. Stored under ~/.cache/grandpi/<kind>/ (XDG_CACHE_HOME respected); a
failure to read or write the cache only costs the time to recompute.
"""
from __future__ import annotations

import hashlib
import os
import pickle
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "grandpi"
_mem: dict[str, Any] = {}      # the latest used last
KEEP = 40                      # most results kept in memory: a race needs about 26 (a speed profile per
                               # car, the line...). Venue after venue they added up to 5 MB each
_src: dict[str, bytes] = {}


def _source(module: str) -> bytes:
    if module not in _src:
        try:
            _src[module] = Path(sys.modules[module].__file__).read_bytes()
        except (KeyError, OSError, TypeError):
            _src[module] = module.encode()
    return _src[module]


def cached(kind: str, key: Any, compute: Callable[[], Any], modules: tuple[str, ...] = ()) -> Any:
    """compute(), remembered in memory and on disk under (kind, key, source of modules)."""
    h = hashlib.sha1(repr(key).encode())
    for m in modules:
        h.update(_source(m))
    name = f"{kind}/{h.hexdigest()[:20]}"
    value = _mem.pop(name, _mem)      # one step each, as the display and web threads both come here
    if value is not _mem:
        _mem[name] = value
        return value
    path = ROOT / f"{name}.pkl"
    try:
        value = pickle.loads(path.read_bytes())
    except Exception:
        value = compute()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))
            tmp.replace(path)
        except OSError:
            pass
    _mem[name] = value
    while len(_mem) > KEEP:
        _mem.pop(list(_mem)[0], None)
    return value
