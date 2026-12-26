"""The Mac retains opaque request keys. Toki gets a count and a receipt number."""

import hashlib
import re
import secrets
import threading
import time

from client import call

LEASE_SECONDS = 16
MAX_KEYS = 100  # Toki shows 99+ at saturation.
TOKEN = re.compile(r"[a-f0-9]{24}")


def request_keys(cards):
    keys = set()
    for card in cards:
        if card.phase == "等你回答" and card.request and card.question:
            key = f"{card.thread}\0{card.request}".encode()
            keys.add(hashlib.sha256(key).hexdigest()[:24])
    return sorted(keys)[:MAX_KEYS]


class Publisher:
    """One lease per open panel. Closing a panel never clears another's questions."""

    def __init__(self):
        self.source = secrets.token_hex(12)

    def update(self, cards):
        try:
            response = call("questions", source=self.source, keys=request_keys(cards))
            return response.get("state", "offline")
        except (OSError, ValueError, AttributeError):
            return "offline"


class Questions:
    """Merge live panel snapshots and retry a batch only until the screen shows it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sources = {}
        self.seen = {}
        self.batch = frozenset()
        self.receipt = 0

    def _live(self):
        now = time.monotonic()
        self.sources = {
            name: entry for name, entry in self.sources.items() if entry[0] > now
        }
        return set().union(*(keys for _, keys in self.sources.values()))

    def replace(self, source, keys):
        if (
            not isinstance(source, str)
            or not TOKEN.fullmatch(source)
            or not isinstance(keys, list)
            or len(keys) > MAX_KEYS
            or any(not isinstance(k, str) or not TOKEN.fullmatch(k) for k in keys)
        ):
            raise ValueError("invalid question snapshot")
        with self.lock:
            self._live()
            if not keys:
                self.sources.pop(source, None)
            elif source in self.sources or len(self.sources) < 32:
                self.sources[source] = (time.monotonic() + LEASE_SECONDS, set(keys))
            else:
                raise ValueError("too many panels")

    def heartbeat(self):
        with self.lock:
            live = self._live()
            unseen = live.difference(self.seen)
            if unseen != self.batch:
                self.batch = frozenset(unseen)
                self.receipt = secrets.randbelow(0x7FFFFFFF) + 1 if unseen else 0
            return {"waiting": min(MAX_KEYS, len(live)), "alert": self.receipt}

    def acknowledge(self, receipt):
        with self.lock:
            if not self.receipt or receipt != self.receipt:
                return
            self.seen.update(dict.fromkeys(self.batch))
            self.batch = frozenset()
            self.receipt = 0
            # Bound memory while preserving outstanding items through short outages.
            if len(self.seen) > 512:
                live = self._live()
                for k in list(self.seen):
                    if len(self.seen) <= 512:
                        break
                    if k not in live:
                        del self.seen[k]
