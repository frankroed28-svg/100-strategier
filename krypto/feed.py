"""LIVE-FEED. Læser den append-only hændelseslog og filtrerer den."""
from __future__ import annotations

import json

from . import config


def read_events(limit=None):
    path = config.DATA_DIR / "events.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if limit is not None:
        return rows[-limit:]
    return rows


def is_shadow(event):
    return event.get("mode") == "shadow"


def filter_events(events, agents=None, mode=None):
    out = []
    for event in events:
        if agents is not None and event.get("agent") not in agents:
            continue
        if mode is not None and event.get("mode") != mode:
            continue
        out.append(event)
    return out
