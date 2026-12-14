"""LOG. Append-only. Ingen handel skrives uden en grund."""
from __future__ import annotations

import json

from . import config
from .state import fmt_hm, fmt_ts, now


def _append(name, line):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (config.DATA_DIR / name).open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def event(agent, action, result="", coin="—", mode="live", **extra):
    """Struktureret hændelse til data/events.jsonl og en læsbar linje i log.txt."""
    ts = now()
    rec = {
        "ts": ts,
        "time": fmt_hm(ts),
        "agent": agent,
        "coin": coin or "—",
        "action": action,
        "result": result,
        "mode": "shadow" if mode == "shadow" else "live",
    }
    rec.update(extra)
    _append("events.jsonl", json.dumps(rec, ensure_ascii=False, default=str))
    _append("log.txt", f"[{fmt_ts(ts)}] [{agent}] {rec['coin']} {action} | {result}")
    return rec


def cap_events(limit=None):
    """Behold kun de seneste linjer, så events.jsonl ikke vokser uden loft."""
    if limit is None:
        limit = int(getattr(config.load(), "event_log_max_lines", 5000))
    path = config.DATA_DIR / "events.jsonl"
    if not path.exists():
        return 0
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) <= limit:
        return len(lines)
    path.write_text("\n".join(lines[-limit:]) + "\n", encoding="utf-8")
    return limit


def trade(kind, reason, **data):
    if not reason or not str(reason).strip():
        raise ValueError("LOG: ingen handel uden grund")
    ts = now()
    rec = {"ts": ts, "time": fmt_ts(ts), "type": kind, "reason": reason, **data}
    _append("trades.jsonl", json.dumps(rec, ensure_ascii=False, default=str))
    return rec
