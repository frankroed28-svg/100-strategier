"""OPRYDNING.

Foreslår at parkere strategier, parametre eller kodeveje der ikke tjener sig hjem.
Før noget kan fjernes, kører en uafhængig retest på hold-out-data som beslutningen
ikke har set. Bekræftes forslaget kun hvis retesten også dumper. Ellers logges
hvorfor det beholdes.

Agenten sletter aldrig filer. Den skriver kun data/cleanup_report.json og .md.
"""
from __future__ import annotations

import json

from . import config
from .riskguard import profit_factor
from .state import fmt_ts, now


def split_trades(trades, holdout_frac=0.30):
    """Kronologisk deling. Beslutningen får præfikset, retesten suffikset. Ingen overlap."""
    rows = list(trades)
    if len(rows) < 2:
        return rows, []
    n_hold = int(round(len(rows) * holdout_frac))
    n_hold = max(1, min(n_hold, len(rows) - 1))
    return rows[:-n_hold], rows[-n_hold:]


def score_pnls(trades, min_n, fail_pf):
    pnls = [float(t["pnl_usd"]) for t in trades]
    n = len(pnls)
    pf = profit_factor(pnls) if pnls else 0.0
    mean = sum(pnls) / n if n else 0.0
    too_small = n < min_n
    failing = (not too_small) and pf < fail_pf and mean < 0
    if too_small:
        why = f"for få handler ({n}/{min_n}) til at dømme"
    elif failing:
        why = f"profitfaktor {pf:.2f} < {fail_pf:g} og gns. {mean:.2f}"
    else:
        shown = "inf" if pf == float("inf") else f"{pf:.2f}"
        why = f"tjener sig hjem (n={n}, pf={shown}, gns. {mean:.2f})"
    return {
        "n": n,
        "pf": None if pf == float("inf") else round(pf, 3),
        "mean": round(mean, 3),
        "earns_keep": not failing,
        "why": why,
    }


def removal_gate(decision_trades, held_out_trades, min_decision=8, min_retest=4, fail_pf=1.0):
    """Uafhængig port. De to lister blandes ikke.

    status bekraeftet = retesten bekræfter at det ikke tjener sig hjem (forslag, ikke sletning).
    status beholdt = enten beslutningen eller retesten siger at det skal blive.
    """
    decision = score_pnls(decision_trades, min_decision, fail_pf)
    if decision["earns_keep"]:
        return {
            "status": "beholdt",
            "action": "ingen",
            "reason": "beholdt på beslutningsgrundlaget: " + decision["why"],
            "beslutning": decision,
            "retest": None,
        }
    retest = score_pnls(held_out_trades, min_retest, fail_pf)
    if not retest["earns_keep"]:
        return {
            "status": "bekraeftet",
            "action": "parker",
            "reason": "uafhængig retest bekræfter at den ikke tjener sig hjem",
            "beslutning": decision,
            "retest": retest,
        }
    return {
        "status": "beholdt",
        "action": "ingen",
        "reason": "retest bekræftede ikke fjernelse: " + retest["why"],
        "beslutning": decision,
        "retest": retest,
    }


def assess(trades, min_decision=8, min_retest=4, fail_pf=1.0, holdout_frac=0.30):
    decision_rows, held_rows = split_trades(trades, holdout_frac)
    return removal_gate(decision_rows, held_rows, min_decision, min_retest, fail_pf)


def _stop_too_tight(trade):
    if trade.get("verdict") == "stop for stramt":
        return True
    reason = (trade.get("exit_reason") or "").lower()
    if "stop" not in reason:
        return False
    mfe = trade.get("mfe_pct")
    tp = trade.get("tp_pct")
    return mfe is not None and tp is not None and mfe >= tp


def assess_stop_param(trades, min_decision=8, min_retest=4, tight_frac=0.5, holdout_frac=0.30):
    """Parameteren sl_pct. Beslutning og retest ser hver sin skive af handlerne."""
    decision_rows, held_rows = split_trades(trades, holdout_frac)

    def _frac(rows, minimum):
        n = len(rows)
        if n < minimum:
            return {"n": n, "frac": None, "fails": False, "why": f"for få handler ({n}/{minimum}) til at dømme"}
        hits = sum(1 for t in rows if _stop_too_tight(t))
        frac = hits / n
        fails = frac >= tight_frac
        return {
            "n": n,
            "frac": round(frac, 3),
            "fails": fails,
            "why": f"{hits}/{n} stop var for stramme" if fails else f"stop-andelen {hits}/{n} er til at leve med",
        }

    decision = _frac(decision_rows, min_decision)
    if not decision["fails"]:
        return {
            "status": "beholdt",
            "action": "ingen",
            "reason": "beholdt på beslutningsgrundlaget: " + decision["why"],
            "beslutning": decision,
            "retest": None,
        }
    retest = _frac(held_rows, min_retest)
    if retest["fails"]:
        return {
            "status": "bekraeftet",
            "action": "parker",
            "reason": "uafhængig retest bekræfter at stoppet sidder for stramt",
            "beslutning": decision,
            "retest": retest,
        }
    return {
        "status": "beholdt",
        "action": "ingen",
        "reason": "retest bekræftede ikke fjernelse: " + retest["why"],
        "beslutning": decision,
        "retest": retest,
    }


def propose(groups, min_decision=8, min_retest=4, fail_pf=1.0, holdout_frac=0.30, tight_frac=0.5):
    """groups: [{kind, name, trades, mode}] hvor mode er 'pnl' eller 'stop'."""
    out = []
    for group in groups:
        if group.get("mode") == "stop":
            result = assess_stop_param(
                group.get("trades") or [], min_decision, min_retest, tight_frac, holdout_frac,
            )
        else:
            result = assess(
                group.get("trades") or [], min_decision, min_retest, fail_pf, holdout_frac,
            )
        result["kind"] = group.get("kind") or "strategi"
        result["name"] = group.get("name") or "?"
        out.append(result)
    return out


def publish(proposals, directory=None):
    """Skriver rapporten. Sletter ingen filer."""
    directory = directory or config.DATA_DIR
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "ts": now(),
        "time": fmt_ts(),
        "sletter_filer": False,
        "note": "Oprydning sletter aldrig filer og fjerner ikke kode af sig selv. Bekræftede punkter er kun forslag.",
        "proposals": proposals,
    }
    (directory / "cleanup_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    lines = ["# Oprydningsforslag", "", report["note"], ""]
    if not proposals:
        lines.append("Ingen grupper at vurdere.")
    for item in proposals:
        lines.append(f"- **{item['status']}** ({item['kind']}) {item['name']}: {item['reason']}")
    lines.append("")
    (directory / "cleanup_report.md").write_text("\n".join(lines), encoding="utf-8")
    return report


def groups_from_state(st, allowed=None):
    """Bygger grupper ud fra lukkede skyggehandler. LIVE og slukkede strategier tælles ikke med."""
    allow = set(allowed) if allowed is not None else None
    by_strategy = {}
    by_path = {}
    stops = []
    for name, acct in st["accounts"].items():
        if name == "live":
            continue
        if allow is not None and name not in allow:
            continue
        for trade in acct.get("closed") or []:
            row = dict(trade)
            row.setdefault("strategy", name)
            by_strategy.setdefault(name, []).append(row)
            path = row.get("code_path") or ("papir-short" if row.get("side") == "short" else "lang")
            by_path.setdefault(path, []).append(row)
            if row.get("mfe_pct") is not None or row.get("verdict"):
                stops.append(row)
    groups = []
    for name, rows in by_strategy.items():
        groups.append({"kind": "strategi", "name": name, "trades": rows, "mode": "pnl"})
    for name, rows in by_path.items():
        groups.append({"kind": "kodevej", "name": name, "trades": rows, "mode": "pnl"})
    if stops:
        groups.append({"kind": "parameter", "name": "sl_pct", "trades": stops, "mode": "stop"})
    return groups


def run(st, cfg, directory=None):
    proposals = propose(
        groups_from_state(st, getattr(cfg, "allowed_strategies", None)),
        min_decision=cfg.cleanup_min_decision,
        min_retest=cfg.cleanup_min_retest,
        fail_pf=cfg.cleanup_fail_pf,
        holdout_frac=cfg.cleanup_holdout_frac,
        tight_frac=cfg.cleanup_stop_tight_frac,
    )
    report = publish(proposals, directory)
    sig = "|".join(f"{p['kind']}:{p['name']}:{p['status']}" for p in proposals)
    return report, sig
