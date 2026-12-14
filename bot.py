#!/usr/bin/env python3
"""Papir-bot. Kun papirpenge: ingen børser, ingen nøgler, ingen rigtige ordrer.

  .venv/bin/python bot.py tick [--dry]
  .venv/bin/python bot.py status
  .venv/bin/python bot.py trades [N]
  .venv/bin/python bot.py feed [N]
  .venv/bin/python bot.py stop
  .venv/bin/python bot.py start
  .venv/bin/python bot.py vagt-nulstil [strategi]
  .venv/bin/python bot.py check
  .venv/bin/python bot.py reset
    .venv/bin/python bot.py cleanup
    .venv/bin/python bot.py rapport
    .venv/bin/python bot.py test-status
"""
from __future__ import annotations

import random
import shutil
import sys
import time

from krypto import (
    analyst, candles, cleanup, config, data, dry, engine, equity, guard, learner, liqbook, logger,
    polymarket, regime, riskguard, scanner, security, signal, snapshot, state, testperiod,
)
from krypto.equity import new_account
from krypto.state import fmt_ts, now
from krypto.text import usd


def _ensure(st, cfg):
    accts = st.setdefault("accounts", {})
    if "live" not in accts:
        accts["live"] = new_account("live", cfg.start_balance_live)
    for name, bal in cfg.balances.items():
        if name not in accts:
            accts[name] = new_account(name, float(bal))
    st.setdefault("guard", {"blocks": [], "halted": {}})
    st.setdefault("control", {"paused": False, "since": None, "reason": ""})
    st.setdefault("post_watch", [])
    st.setdefault("watchlist", {})
    st.setdefault("seccache", {})
    st.setdefault("liqhist", {})


def _mode(name):
    return "live" if name == "live" else "shadow"


def _targets(market, st, cfg, live_arm):
    if market.get("kind") == "polymarket":
        return [("polymarket", cfg.arms["polymarket"])]
    out = [(name, cfg.arms[name]) for name in cfg.allowed_strategies if cfg.arms[name].market == "dex"]
    out.append(("live", live_arm))
    return out


def tick(offline=False):
    cfg = config.load()
    if offline:
        cfg.offline = True
    with state.lock():
        return _tick(cfg)


def _tick(cfg):
    st = state.load(cfg)
    _ensure(st, cfg)
    if testperiod.maybe_start(st, cfg):
        logger.event(
            "KAPITAL", "test-start",
            f"TEST_START {st['test_window']['test_start']} TEST_END {st['test_window']['test_end']}",
            coin="—", mode="live",
        )
    else:
        st["test_window"] = testperiod.load(cfg)
    if not testperiod.allows(cfg):
        logger.event("KAPITAL", "test-slut", "TEST_END nået. Ingen handel.", coin="—", mode="live")
        state.save(st)
        return st
    t0 = now()
    client = dry.DryClient(st.get("ticks", 0)) if cfg.offline else data.LiveClient()
    rng = random.Random((st.get("ticks") or 0) + 17) if cfg.offline else random
    positions = [(n, p) for n, a in st["accounts"].items() for p in a["positions"]]
    st["_pos_keys"] = {p["key"] for _, p in positions}
    extra = [(p["key"], p["chain"], p["token"]) for _, p in positions if p.get("chain") != "polymarket"]
    markets, sstats = scanner.refresh(st, cfg, client, extra)
    st.pop("_pos_keys", None)
    for err in sstats["errors"][:3]:
        logger.event("SKANNER", "datakilde", str(err), coin="—", mode="live")
    lh = st.setdefault("liqhist", {})
    for key, market in markets.items():
        if market.get("kind") != "dex":
            continue
        hist = lh.setdefault(key, [])
        hist.append([round(t0), round(market["liq"]), market["price"]])
        del hist[:-cfg.liqhist_len]
    held = {p["key"] for _, p in positions}
    for key in list(lh):
        if key not in markets and key not in held and key not in st["watchlist"]:
            del lh[key]

    candle_stats = candles.attach(st, cfg, markets, client)
    ctx = candles.context(st, cfg, markets, client)
    ctx["liq_history"] = liqbook.record_markets(markets, t0)
    ctx["now"] = t0
    logger.event(
        "SKANNER", "lys",
        f"{candle_stats['pools']} puljer, {candle_stats['calls']} kald, {candle_stats['trades']} handler"
        + (f" | {candle_stats['note']}" if candle_stats.get("note") else ""),
        coin="—", mode="live",
    )
    rg = regime.update(st, markets, cfg, client)
    learned = learner.update(st, cfg, rng)
    live_name = learned["arm"] if learned["arm"] in cfg.arms else cfg.learner_default_arm
    live_arm = cfg.arms[live_name]

    closed_n = 0
    for name, acct in st["accounts"].items():
        for pos in list(acct["positions"]):
            arm = cfg.arms.get(pos.get("arm"), live_arm)
            market = markets.get(pos["key"])
            why = None
            if (
                getattr(arm, "exit_dry_volume", False) and market
                and market.get("vol_ratio") is not None and market["vol_ratio"] < 0.8
                and (now() - pos["opened"]) > 600
            ):
                why = "volumen tørrer ud"
            if (
                why is None and getattr(arm, "exit_liq_drop", False) and market
                and pos.get("entry_liq") and market.get("liq", 0) <= pos["entry_liq"] * 0.80
            ):
                why = "likviditet faldt mindst 20% fra indgang"
            if why is None:
                why = engine.manage(acct, pos, market, arm, cfg, rng)
            if not why:
                continue
            pnl, pct, summary = engine.close(
                acct, pos, market, cfg, why, arm.cooldown_min, rng, rg.get("label"),
            )
            riskguard.schedule_watch(st, summary, cfg.post_watch_ticks)
            closed_n += 1
            tag = "PAPIR-SHORT (simuleret) " if pos.get("paper_short") else ""
            logger.event(
                "UDFØRELSE", f"luk {tag}{pos['symbol']}", f"{pct:+.1f}% ({usd(pnl)}) | {why}",
                coin=pos["symbol"], mode=_mode(name), strategy=pos.get("arm"),
            )
    evals = riskguard.advance_watch(st, markets, cfg)
    for rec in evals:
        logger.event(
            "RISIKOVAGT", "vurdering", f"{rec['verdict']} MFE {rec['mfe_pct']:+.1f}% MAE {rec['mae_pct']:+.1f}%",
            coin=rec.get("coin") or "—", mode=rec.get("mode") or "shadow", strategy=rec.get("strategy"),
        )
    blocks = riskguard.refresh_accounts(st, cfg)

    guard_blocks = 0
    for name, acct in st["accounts"].items():
        arm = cfg.arms.get(name) if name != "live" else live_arm
        if arm is None:
            continue
        for pos in acct["positions"]:
            market = markets.get(pos["key"]) or {
                "symbol": pos["symbol"], "liq": pos.get("prev_liq") or 0, "price": pos.get("last_price") or 0,
                "kind": "polymarket" if pos.get("outcome") else "dex", "chain": pos.get("chain"),
                "quote": "USDC" if pos.get("outcome") else "SOL", "strategy": pos.get("arm"),
            }
            decision = guard.inspect_position(st, cfg, pos.get("arm") or name, arm, pos, market, _mode(name))
            if decision["action"] != "ok":
                guard.record(st, cfg, decision)
                if decision["action"] == "block":
                    guard_blocks += 1

    cand = {}
    sig_counts = {}
    for market in markets.values():
        if "key" not in market:
            market["key"] = f"{market.get('chain')}:{market.get('token')}"
        for name, arm in _targets(market, st, cfg, live_arm):
            if market.get("kind") == "polymarket":
                ok, flags, side, meta = polymarket.evaluate(market, arm)
            else:
                ok, flags, side, meta = signal.signal(market, arm, cfg, ctx)
            if not ok:
                continue
            sig_counts[arm.name] = sig_counts.get(arm.name, 0) + 1
            cand.setdefault(market["key"], []).append((name, arm, flags, side, meta))
    if sig_counts:
        logger.event(
            "SIGNAL", "pr-strategi",
            " ".join(f"{k}:{v}" for k, v in sorted(sig_counts.items())),
            coin="—", mode="live",
        )

    paused = bool(st["control"].get("paused"))
    opened = []
    sized = 0
    rug_fail = 0
    skipped_live = 0
    for key, wants in cand.items():
        market = markets[key]
        facts, err, _did = (None, None, False)
        if market.get("kind") != "polymarket":
            facts, err, _did = security.facts(market, st, cfg, client)
        for name, arm, flags, side, meta in wants:
            acct = st["accounts"][name]
            mode = _mode(name)
            if any(p["key"] == key for p in acct["positions"]) or acct["cooldowns"].get(key, 0) > now():
                continue
            pre = guard.inspect_signal(st, cfg, name if name != "live" else arm.name, arm, market, None, mode)
            if name == "live":
                pre["strategy"] = arm.name
            if pre["action"] != "ok":
                guard.record(st, cfg, pre)
                guard_blocks += 1
                continue
            rules = security.market_rules(market, arm, lh.get(key, [])[:-1])
            if rules:
                logger.event("SIGNAL", "afvist", rules[0], coin=market["symbol"], mode=mode, strategy=arm.name)
                continue
            if market.get("kind") != "polymarket":
                fails, notes = security.security_rules(facts, arm) if not err else ([err], [])
                if fails:
                    rug_fail += 1
                    logger.event("RUGTJEK", "afvist", "; ".join(fails[:3]), coin=market["symbol"], mode=mode, strategy=arm.name)
                    continue
                logger.event("RUGTJEK", "godkendt", ", ".join(notes[:3]), coin=market["symbol"], mode=mode, strategy=arm.name)
            else:
                notes = ["polymarket"]
            if acct.get("risk_block"):
                logger.event("RISIKOVAGT", "blok", acct["risk_block"], coin=market["symbol"], mode=mode, strategy=arm.name)
                continue
            if name == "live":
                if rg["score"] < arm.regime_min:
                    skipped_live += 1
                    logger.event("REGIME", "springer over", f"regime {rg['score']:.0f} < {arm.regime_min}", coin=market["symbol"], mode="live", strategy=arm.name)
                    continue
                blocked = learner.blocked_reason(learned, learner.features(market, facts, rg))
                if blocked:
                    skipped_live += 1
                    logger.event("LÆRING", "blok", blocked, coin=market["symbol"], mode="live", strategy=arm.name)
                    continue
                shadow = st["accounts"].get(arm.name) or {"closed": []}
                ok, why = riskguard.prelive(shadow.get("closed") or [], cfg.prelive_min_trades, cfg.prelive_min_pf, f"{arm.name}|{side}|{arm.signal}")
                if not ok:
                    skipped_live += 1
                    logger.event("RISIKOVAGT", "skygge", why, coin=market["symbol"], mode="live", strategy=arm.name)
                    continue
            if paused:
                continue
            mult = round(rg["mult"] * learned["kelly_mult"], 2) if name == "live" else 1.0
            usd_size, note = engine.size(acct, market, arm, cfg, mult)
            if usd_size <= 0:
                logger.event("STØRRELSE", "afvist", note, coin=market["symbol"], mode=mode, strategy=arm.name)
                continue
            post = guard.inspect_signal(st, cfg, arm.name, arm, market, usd_size, mode)
            if post["action"] != "ok":
                guard.record(st, cfg, post)
                guard_blocks += 1
                continue
            sized += 1
            logger.event("STØRRELSE", "størrelse", note, coin=market["symbol"], mode=mode, strategy=arm.name)
            reason = f"signal: {', '.join(flags)} | {', '.join(notes)} | {note}"
            feats = learner.features(market, facts, rg)
            pos = engine.open_pos(acct, market, usd_size, arm, cfg, reason, feats, side, meta, rng)
            if not pos:
                continue
            opened.append(pos["symbol"])
            action = "PAPIR-SHORT (simuleret) " + pos["symbol"] if pos["paper_short"] else "papirkøb " + pos["symbol"]
            logger.event("UDFØRELSE", action, f"{usd(usd_size)} | {reason}", coin=pos["symbol"], mode=mode, strategy=arm.name)

    report, sig = cleanup.run(st, cfg)
    if sig != st.get("cleanup_sig"):
        kept = sum(1 for p in report["proposals"] if p["status"] == "beholdt")
        confirmed = sum(1 for p in report["proposals"] if p["status"] == "bekraeftet")
        logger.event("OPRYDNING", "forslag", f"{confirmed} bekræftet, {kept} beholdt. Filer slettes ikke.", coin="—", mode="live")
        st["cleanup_sig"] = sig
    else:
        logger.event("OPRYDNING", "status", "ingen nye forslag. Filer slettes ikke.", coin="—", mode="live")

    vals = equity.update(st, "tick")
    halted = list((st.get("guard") or {}).get("halted") or {})
    logger.event("SKANNER", "opdateret", f"{len(markets)} markeder, {sstats.get('new', 0)} nye", coin="—", mode="live")
    logger.event("SIGNAL", "kandidater", f"{len(cand)} mønter", coin="—", mode="live")
    logger.event("RUGTJEK", "status", f"{rug_fail} afvist", coin="—", mode="live")
    logger.event("REGIME", "score", regime.text(rg), coin="—", mode="live")
    logger.event("LÆRING", "følger", f"LIVE følger {live_arm.label}. {learned.get('kelly_note', '')}", coin="—", mode="live")
    logger.event("VAGTEN", "status", f"{guard_blocks} blokeringer. vagt-stop: {', '.join(halted) or 'ingen'}", coin="—", mode="live")
    logger.event("STØRRELSE", "status", f"{sized} størrelser", coin="—", mode="live")
    logger.event("UDFØRELSE", "status", f"{len(opened)} åbnet, {closed_n} lukket", coin="—", mode="live")
    day_blocks = [n for n, why in blocks.items() if why]
    logger.event("RISIKOVAGT", "status", ("begrænset: " + ", ".join(day_blocks)) if day_blocks else "ingen daglig grænse eller drawdown-stop", coin="—", mode="live")
    logger.event("KAPITAL", "egenkapital", " ".join(f"{n} {usd(v)}" for n, v in vals.items()), coin="—", mode="live")

    st["ticks"] = st.get("ticks", 0) + 1
    st["last_tick"] = now()
    st["agents"] = {
        "regime": {k: rg.get(k) for k in ("score", "label", "sol", "eth", "breadth", "mult")},
        "learner": {"arm": live_name, "kelly": learned.get("kelly_mult"), "blocked": list(learned.get("blocked") or {})},
        "guard": {"halted": halted, "blocks": guard_blocks},
        "opened": opened,
    }
    logger.event(
        "KAPITAL", "tick",
        f"#{st['ticks']} markeder {len(markets)} lyspuljer {candle_stats['pools']} kald {candle_stats['calls']} "
        f"signaler {sum(sig_counts.values())} vagt {guard_blocks} åbnet {len(opened)} "
        f"LIVE følger {live_arm.label} ({now() - t0:.1f}s)" + (" [TØR]" if cfg.offline else ""),
        coin="—", mode="live",
    )
    logger.cap_events()
    snapshot.write(st, cfg)
    state.save(st)
    return st


def status_text():
    cfg = config.load()
    st = state.load(cfg)
    _ensure(st, cfg)
    ctrl = st.get("control") or {}
    halted = (st.get("guard") or {}).get("halted") or {}
    head = "STOPPET" if ctrl.get("paused") else "KØRER"
    lines = [f"{head} — papirpenge — {fmt_ts(st.get('last_tick') or now())}"]
    if not cfg.polymarket_enabled:
        lines.append("Polymarket: deaktiveret indtil Frank beslutter (allokering 0)")
    for name, acct in st["accounts"].items():
        if name == "live":
            label = "LIVE"
        elif name in cfg.arms:
            label = cfg.arms[name].label
        else:
            label = name
        extra = ""
        if name in halted:
            extra = "  VAGT-STOP"
        elif acct.get("risk_block"):
            extra = "  RISIKO"
        lines.append(
            f"{label:<18} {usd(equity.account_equity(acct)):>10}  "
            f"V/T {acct['wins']}/{acct['losses']}  åbne {len(acct['positions'])}{extra}"
        )
    lines.append("REGIME: " + regime.text(st.get("regime") or {}))
    arm = (st.get("learner") or {}).get("arm")
    if arm in cfg.arms:
        lines.append(f"LIVE følger: {cfg.arms[arm].label}")
    if halted:
        lines.append("Vagt-stop: " + ", ".join(cfg.arms[n].label if n in cfg.arms else n for n in halted))
    return "\n".join(lines)


def stop_all(why="manuel stop"):
    cfg = config.load()
    with state.lock(wait=True):
        st = state.load(cfg)
        _ensure(st, cfg)
        pos = [(n, p) for n, a in st["accounts"].items() for p in a["positions"]]
        mk = {}
        by_chain = {}
        for _, p in pos:
            if p.get("chain") and p["chain"] != "polymarket":
                by_chain.setdefault(p["chain"], set()).add(p["token"])
        client = data.LiveClient()
        quotes = {s.upper() for s in cfg.quote_symbols}
        for chain, toks in by_chain.items():
            try:
                pairs = client.quotes(chain, sorted(toks), cfg)
            except Exception as exc:  # noqa: BLE001
                logger.event("UDFØRELSE", "stop", f"kurs fejlede for {chain}: {exc}", coin="—", mode="live")
                continue
            for token in toks:
                pair = scanner.pick_pair(pairs, token, quotes)
                if pair:
                    mk[f"{chain}:{token}"] = scanner.summarize(pair)
        out = []
        for name, p in pos:
            acct = st["accounts"][name]
            market = mk.get(p["key"])
            reason = why
            if market is None:
                market = {"price": p["last_price"], "liq": p.get("prev_liq") or p["entry_liq"]}
                reason = why + " (sidste kendte pris)"
            arm = cfg.arms.get(p.get("arm"), cfg.arms[cfg.learner_default_arm])
            exit_regime = (st.get("regime") or {}).get("label")
            pnl, pct, _summary = engine.close(
                acct, p, market, cfg, reason, arm.cooldown_min, None, exit_regime,
            )
            out.append(f"{p['symbol']} {pct:+.1f}% ({usd(pnl)})")
        st["control"] = {"paused": True, "since": now(), "reason": why}
        equity.update(st, "stop")
        state.save(st)
        logger.event("KAPITAL", "stop", f"{len(out)} positioner lukket. Nye køb er pauset.", coin="—", mode="live")
    return out


def start_trading():
    cfg = config.load()
    with state.lock(wait=True):
        st = state.load(cfg)
        _ensure(st, cfg)
        st["control"] = {"paused": False, "since": now(), "reason": "manuel start"}
        state.save(st)
        logger.event("KAPITAL", "start", "handel genoptaget (papir). Vagt-stop nulstilles ikke her.", coin="—", mode="live")


def reset_guard(name=None):
    cfg = config.load()
    with state.lock(wait=True):
        st = state.load(cfg)
        _ensure(st, cfg)
        guard.reset(st, name)
        state.save(st)
        logger.event("VAGTEN", "nulstil", "vagt-stop ophævet" + (f" for {name}" if name else ""), coin="—", mode="live", strategy=name, symbol="—", reason="manuel nulstilling", guard_action="flag")


def check():
    ok = True
    probes = (
        ("DexScreener", lambda: data.dex_discovery(12)),
        ("CoinGecko", lambda: data.coingecko_prices(12)),
        ("RugCheck", lambda: data.rugcheck_report("So11111111111111111111111111111111111111112", 12)),
    )
    for name, fn in probes:
        try:
            fn()
            print("OK  ", name)
        except Exception as exc:  # noqa: BLE001
            ok = False
            print("FEJL", name, exc)
    if config.load().polymarket_enabled:
        try:
            data.polymarket_markets(config.load())
            print("OK   Polymarket")
        except Exception as exc:  # noqa: BLE001
            ok = False
            print("FEJL Polymarket", exc)
    else:
        print("FRA  Polymarket (deaktiveret indtil Frank beslutter)")
    return ok


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "hjælp"
    if cmd == "tick":
        tick(offline="--dry" in argv)
        print(status_text())
    elif cmd == "status":
        print(status_text())
    elif cmd == "trades":
        path = config.DATA_DIR / "trades.jsonl"
        n = int(argv[1]) if len(argv) > 1 else 10
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines()[-n:]:
                print(line)
    elif cmd == "feed":
        from krypto import feed
        n = int(argv[1]) if len(argv) > 1 else 20
        for row in feed.read_events(n):
            print(f"{row.get('time')} {row.get('agent')} {row.get('coin')} {row.get('action')} | {row.get('result')}")
    elif cmd == "stop":
        sold = stop_all()
        print(f"STOPPET: {len(sold)} papirpositioner lukket.")
        for line in sold:
            print(" ", line)
    elif cmd == "start":
        start_trading()
        print("KØRER: nye papirkøb er tilladt igen. Vagt-stop kræver vagt-nulstil.")
    elif cmd == "vagt-nulstil":
        name = argv[1] if len(argv) > 1 else None
        reset_guard(name)
        print("Vagt-stop nulstillet." if not name else f"Vagt-stop nulstillet for {name}.")
    elif cmd == "check":
        sys.exit(0 if check() else 1)
    elif cmd == "reset":
        data_dir = config.DATA_DIR
        if data_dir.exists():
            dst = data_dir.parent / f"{data_dir.name}-arkiv-{time.strftime('%Y%m%d-%H%M%S')}"
            shutil.move(str(data_dir), str(dst))
            print("arkiveret til", dst)
        print("ny tilstand ved næste tick")
    elif cmd == "rapport":
        cfg = config.load()
        text = analyst.write_rapport(testperiod.load(cfg))
        print(text)
    elif cmd == "test-status":
        cfg = config.load()
        text, code = testperiod.status_text(cfg)
        print(text)
        sys.exit(code)
    elif cmd == "cleanup":
        cfg = config.load()
        with state.lock(wait=True):
            st = state.load(cfg)
            _ensure(st, cfg)
            report, _sig = cleanup.run(st, cfg)
            state.save(st)
        print(report["note"])
        for item in report["proposals"]:
            print(f"  {item['status']} {item['kind']} {item['name']}: {item['reason']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
