"""Fælles testvindue. TEST_START sættes af det første Actions-tick."""
from __future__ import annotations

import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from . import config
from .equity import new_account

ZONE = ZoneInfo("Europe/Copenhagen")
FILE = "test_window.json"


def _path():
    return config.DATA_DIR / FILE


def load(cfg=None):
    cfg = cfg or config.load()
    path = _path()
    data = {"test_start": None, "test_end": cfg.test_end}
    if path.exists():
        try:
            data.update(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            pass
    data["test_end"] = data.get("test_end") or cfg.test_end
    return data


def save(data):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _now(moment=None, end=None):
    if moment is not None:
        if moment.tzinfo is None and end is not None:
            return moment.replace(tzinfo=end.tzinfo)
        return moment
    return datetime.now(ZONE)


def allows(cfg=None, moment=None, data=None):
    cfg = cfg or config.load()
    data = data or load(cfg)
    end = datetime.fromisoformat(data["test_end"])
    return _now(moment, end) < end


def status_text(cfg=None, moment=None):
    data = load(cfg)
    if not allows(cfg, moment, data):
        return f"TEST_END nået ({data['test_end']}). Ingen handel.", 2
    start = data.get("test_start") or "sættes ved første Actions-tick"
    return f"Test kører. TEST_START {start}. TEST_END {data['test_end']}.", 0


def _reset_accounts(st, cfg):
    accounts = {"live": new_account("live", cfg.start_balance_live)}
    for name, bal in cfg.balances.items():
        accounts[name] = new_account(name, float(bal))
    st["accounts"] = accounts
    st["watchlist"] = {}
    st["learner"] = {}
    st["guard"] = {"blocks": [], "halted": {}}
    st["post_watch"] = []
    st["ticks"] = 0
    st["liqhist"] = {}
    st["seccache"] = {}
    for name in ("events.jsonl", "analysis.jsonl", "equity.csv", "curves.csv", "trades.jsonl"):
        path = config.DATA_DIR / name
        if path.exists():
            path.unlink()


def maybe_start(st, cfg, moment=None, actions=None):
    """Sætter TEST_START én gang på Actions og nulstiller alle papirkonti."""
    if actions is None:
        actions = os.environ.get("GITHUB_ACTIONS") == "true"
    data = load(cfg)
    if not actions or data.get("test_start"):
        st["test_window"] = data
        return False
    moment = _now(moment)
    data["test_start"] = moment.replace(microsecond=0).isoformat()
    data["test_end"] = cfg.test_end
    save(data)
    _reset_accounts(st, cfg)
    st["test_window"] = data
    return True
