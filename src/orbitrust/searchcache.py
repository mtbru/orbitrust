"""
Catalogue searches (Sentinel-1 passes, Sentinel-2 scenes), on disk.

A search whose time window ended more than SETTLED_DAYS ago gets no new
products any more (late products arrive within a day or two), so its
answer is kept for KEEP_SETTLED_S; a window that reaches closer to now
is kept for KEEP_RECENT_S only. The cache holds the catalogue's raw
items, so the engine reads the same answer as from the catalogue.

The lifetimes are service settings, not method parameters: they never
change a verdict and do not appear in a record.
"""

import os
import json
import time
import hashlib
from datetime import datetime, timedelta, timezone

from orbitrust.config import settings

SETTLED_DAYS = 5
KEEP_SETTLED_S = 30 * 86400
KEEP_RECENT_S = 3600


def lifetime(end, now=None):
    """Seconds an answer for a window ending at end stays valid."""
    now = now or datetime.now(timezone.utc)
    settled = end < now - timedelta(days=SETTLED_DAYS)
    return KEEP_SETTLED_S if settled else KEEP_RECENT_S


def path_for(kind, body):
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:24]
    return settings().cache / "search" / kind / f"{key}.json"


def cached(kind, body, end, fetch):
    """fetch()'s answer for this search body, from disk while valid."""
    path = path_for(kind, body)
    if path.exists():
        stored = json.loads(path.read_text())
        if time.time() - stored["saved_at"] < lifetime(end):
            return stored["items"]

    items = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(f".{os.getpid()}.{time.monotonic_ns()}.tmp")
    partial.write_text(json.dumps({"saved_at": time.time(), "body": body, "items": items}))
    partial.replace(path)
    return items
