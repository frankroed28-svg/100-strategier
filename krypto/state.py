"""Tilstand (atomisk JSON) og fil-lås."""
from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config

ZONE = ZoneInfo("Europe/Copenhagen")


def now():
    return time.time()


def fmt_ts(ts=None):
    return datetime.fromtimestamp(ts or time.time(), ZONE).strftime("%Y-%m-%d %H:%M:%S")


def fmt_hm(ts=None):
    return datetime.fromtimestamp(ts or time.time(), ZONE).strftime("%H:%M:%S")


def day_key(ts=None):
    return datetime.fromtimestamp(ts or time.time(), ZONE).strftime("%Y-%m-%d")


def new_state(cfg):
    from .equity import new_account

    accts = {"live": new_account("live", cfg.start_balance_live)}
    for name, bal in cfg.balances.items():
        accts[name] = new_account(name, float(bal))
    return {
        "version": 1,
        "created": now(),
        "accounts": accts,
        "watchlist": {},
        "seccache": {},
        "liqhist": {},
        "ticks": 0,
        "last_tick": None,
        "stats": {},
        "agents": {},
        "control": {"paused": False, "since": None, "reason": ""},
        "post_watch": [],
        "prev_ranks": {},
        "cleanup_sig": "",
        "guard": {"blocks": [], "halted": {}},
    }


def load(cfg):
    path = config.DATA_DIR / "state.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return new_state(cfg)


def save(st):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = config.DATA_DIR / "state.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def lock(wait=False):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    handle = open(config.DATA_DIR / ".lock", "w", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise SystemExit("En anden tick kører allerede (lås) — springer over.")
    try:
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()
