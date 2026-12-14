"""LÆRING.

Thompson-sampling vælger hvilken aktiv strategi LIVE følger.
Grupper blokeres først når der er et mindstemål af handler, og kun for LIVE.
Skyggekonti bliver ved med at handle, så der kommer nye data.
Polymarket er ikke med i udvalget.
"""
from __future__ import annotations

import json
import random

from . import config, logger
from .state import fmt_ts, now


def features(market, facts, regime):
    return {
        "liq_k": round(market["liq"] / 1000, 1),
        "age_h": round((market.get("age_min") or 0) / 60, 2),
        "fdv_k": round((market.get("fdv") or 0) / 1000, 1),
        "vol_x": round(market["vol_ratio"], 1) if market.get("vol_ratio") else None,
        "m5": market.get("ch_m5"),
        "chain": market.get("chain"),
        "top10": (facts or {}).get("top10"),
        "holders": (facts or {}).get("holders"),
        "regime": regime.get("label"),
        "kind": market.get("kind") or "dex",
    }


def _bucket(value, edges, names):
    if value is None:
        return None
    for edge, name in zip(edges, names):
        if value < edge:
            return name
    return names[-1]


def buckets(feats):
    return {
        "likviditet": _bucket(feats.get("liq_k"), [40, 150, 1e18], ["<$40k", "$40-150k", "≥$150k"]),
        "alder": _bucket(feats.get("age_h"), [1, 6, 48, 1e18], ["<1t", "1-6t", "6-48t", ">48t"]),
        "5m": _bucket(feats.get("m5"), [0, 8, 1e18], ["<0%", "0-8%", "≥8%"]),
        "volumen": "ingen" if not feats.get("vol_x") else _bucket(feats.get("vol_x"), [5, 1e18], ["<5x", "≥5x"]),
        "kæde": feats.get("chain"),
        "regime": feats.get("regime"),
        "marked": feats.get("kind"),
    }


def select_blocks(table, min_samples, max_mean, limit=4):
    """Blokerer kun grupper med mindst min_samples og klart negativt snit."""
    found = []
    for feat, groups in table.items():
        for name, stats in groups.items():
            if stats["n"] >= min_samples and stats["mean"] < max_mean:
                found.append((stats["mean"], feat, name, stats))
    found.sort()
    out = {}
    for _, feat, name, stats in found[:limit]:
        out[f"{feat}={name}"] = {
            "feat": feat,
            "bucket": name,
            "mean": stats["mean"],
            "n": stats["n"],
        }
    return out


def record(acct_name, pos, pnl_pct, reason):
    if acct_name == "live":
        return
    rec = {
        "ts": now(), "time": fmt_ts(), "acct": acct_name, "symbol": pos["symbol"],
        "pct": round(pnl_pct, 2), "win": pnl_pct > 0, "reason": reason, "x": pos.get("features") or {},
    }
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (config.DATA_DIR / "features.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


def _rows():
    path = config.DATA_DIR / "features.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def feature_table():
    table = {}
    for row in _rows():
        for feat, bucket in buckets(row.get("x") or {}).items():
            if bucket is None:
                continue
            cell = table.setdefault(feat, {}).setdefault(bucket, {"n": 0, "sum": 0.0, "wins": 0})
            cell["n"] += 1
            cell["sum"] += row.get("pct") or 0
            cell["wins"] += 1 if row.get("pct", 0) > 0 else 0
    out = {}
    for feat, groups in table.items():
        out[feat] = {}
        for bucket, cell in groups.items():
            n = cell["n"]
            out[feat][bucket] = {
                "n": n,
                "mean": round(cell["sum"] / n, 2) if n else 0,
                "winrate": round(cell["wins"] / n * 100) if n else 0,
            }
    return out


def blocked_reason(learner_state, feats):
    grouped = buckets(feats)
    for key, item in (learner_state.get("blocked") or {}).items():
        if grouped.get(item["feat"]) == item["bucket"]:
            return f"LÆRING blokerer {key} (gns. {item['mean']:+.1f}%, n={item['n']})"
    return None


def _change(state, message):
    state.setdefault("changes", []).append({"ts": now(), "msg": message})
    del state["changes"][:-30]
    logger.event("LÆRING", message, message, coin="—", mode="live")


def update(st, cfg, rng=None):
    rng = rng or (random.Random(0) if getattr(cfg, "offline", False) else random)
    learner = st.setdefault("learner", {"arm": cfg.learner_default_arm, "since": now(), "changes": [], "blocked": {}})
    table = feature_table()
    learner["table"] = table
    blocked = select_blocks(table, cfg.feature_min_samples, cfg.feature_block_expectancy)
    for key in set(blocked) - set(learner.get("blocked") or {}):
        _change(learner, f"Blokerer {key} for LIVE: gns. {blocked[key]['mean']:+.1f}% over {blocked[key]['n']} handler")
    for key in set(learner.get("blocked") or {}) - set(blocked):
        _change(learner, f"Fjerner blokering {key}")
    learner["blocked"] = blocked

    names = [n for n in cfg.learner_arms if n in cfg.allowed_strategies and n in st["accounts"]]
    post = {}
    for name in names:
        alpha, beta = 1.0, 1.0
        hist = st["accounts"][name].get("results") or []
        for k, pct in enumerate(reversed(hist)):
            weight = cfg.learner_discount ** k
            score = min(1.0, max(0.0, 0.5 + pct / 40.0))
            alpha += weight * score
            beta += weight * (1 - score)
        post[name] = {
            "a": round(alpha, 2), "b": round(beta, 2),
            "mean": round(alpha / (alpha + beta), 3), "n": len(hist),
            "sample": round(rng.betavariate(alpha, beta), 3),
        }
    learner["posterior"] = post
    current = learner.get("arm") or cfg.learner_default_arm
    if current not in names:
        current = cfg.learner_default_arm
    eligible = {k: v for k, v in post.items() if v["n"] >= cfg.learner_min_trades}
    if eligible and now() - learner.get("since", 0) >= cfg.learner_switch_min * 60:
        best = max(eligible, key=lambda k: eligible[k]["sample"])
        current_mean = post.get(current, {}).get("mean", 0.5)
        if best != current and eligible[best]["mean"] >= current_mean - 0.02:
            _change(
                learner,
                f"LIVE skifter til {cfg.arms[best].label}: Thompson {eligible[best]['sample']:.2f} "
                f"mod {current_mean:.2f}",
            )
            learner["arm"] = best
            learner["since"] = now()
            current = best
    learner["arm"] = current

    recent = (st["accounts"].get(current) or {}).get("results") or []
    recent = recent[-30:]
    learner["kelly_mult"] = 1.0
    learner["kelly_note"] = "for få handler (<8) → 1.0x"
    if len(recent) >= 8:
        wins = [x for x in recent if x > 0]
        losses = [-x for x in recent if x <= 0]
        p = len(wins) / len(recent)
        if wins and losses:
            ratio = (sum(wins) / len(wins)) / (sum(losses) / len(losses))
        else:
            ratio = 3.0 if wins else 0.1
        kelly = p - (1 - p) / ratio if ratio > 0 else -1
        mult = max(0.5, min(1.5, 1 + 4 * cfg.kelly_fraction * kelly))
        learner["kelly_mult"] = round(mult, 2)
        learner["kelly_note"] = f"p={p:.2f}, gevinst/tab={ratio:.2f} → {mult:.2f}x"
    return learner
