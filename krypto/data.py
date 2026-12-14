"""Gratis, nøglefri, skrivebeskyttede kald. Ingen børser, ingen ordrer."""
from __future__ import annotations

import time

import requests

from . import polymarket

DEX = "https://api.dexscreener.com"
RUGCHECK = "https://api.rugcheck.xyz/v1"
GOPLUS = "https://api.gopluslabs.io/api/v1/token_security"
GOPLUS_CHAIN = {"ethereum": "1", "bsc": "56", "base": "8453", "arbitrum": "42161"}
GT = "https://api.geckoterminal.com/api/v2"
GT_NET = {"solana": "solana", "base": "base", "ethereum": "eth", "bsc": "bsc", "arbitrum": "arbitrum"}

_session = requests.Session()
_session.headers["User-Agent"] = "100-strategier-paper/1.0 (papir, kun laesning)"


def get_json(url, timeout=20, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            response = _session.get(url, timeout=timeout)
            if response.status_code == 429:
                time.sleep(1 + i)
                last = RuntimeError("429 rate limited")
                continue
            response.raise_for_status()
            return response.json()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.4 + i)
    raise last


def dex_discovery(timeout=20):
    out = {}
    errors = []
    for name, path in (
        ("profile", "/token-profiles/latest/v1"),
        ("boost", "/token-boosts/latest/v1"),
        ("topboost", "/token-boosts/top/v1"),
    ):
        try:
            for item in get_json(DEX + path, timeout):
                if not item.get("tokenAddress") or not item.get("chainId"):
                    continue
                key = f"{item['chainId']}:{item['tokenAddress']}"
                row = out.setdefault(key, {"chain": item["chainId"], "address": item["tokenAddress"], "src": set()})
                row["src"].add(name)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
    out["_errors"] = errors
    return out


def gecko_combos(chains):
    return [(c, kind) for c in chains if c in GT_NET for kind in ("trending_pools", "new_pools")]


def gecko_discovery(combos, timeout=20):
    out = {}
    errors = []
    for chain, path in combos:
        name = "trending" if path.startswith("trending") else "newpool"
        try:
            response = _session.get(f"{GT}/networks/{GT_NET[chain]}/{path}", timeout=min(timeout, 10))
            if response.status_code == 429:
                errors.append(f"gecko {chain}/{name}: 429")
                break
            response.raise_for_status()
            data = response.json()["data"]
        except Exception as exc:  # noqa: BLE001
            errors.append(f"gecko {chain}/{name}: {exc}")
            continue
        for item in data:
            tid = (((item.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "")
            addr = tid.split("_", 1)[1] if "_" in tid else None
            if not addr:
                continue
            key = f"{chain}:{addr}"
            row = out.setdefault(key, {"chain": chain, "address": addr, "src": set()})
            row["src"].add(name)
        time.sleep(1.5)
    out["_errors"] = errors
    return out


def dex_tokens(chain, addresses, timeout=20):
    found = []
    for i in range(0, len(addresses), 30):
        chunk = addresses[i:i + 30]
        data = get_json(f"{DEX}/tokens/v1/{chain}/{','.join(chunk)}", timeout)
        if isinstance(data, list):
            found.extend(data)
    return found


def rugcheck_report(mint, timeout=20):
    return get_json(f"{RUGCHECK}/tokens/{mint}/report", timeout)


def goplus(chain, address, timeout=20):
    cid = GOPLUS_CHAIN.get(chain)
    if not cid:
        return None
    data = get_json(f"{GOPLUS}/{cid}?contract_addresses={address}", timeout)
    if data.get("code") != 1:
        raise RuntimeError(f"goplus code {data.get('code')}: {data.get('message')}")
    return (data.get("result") or {}).get(address.lower())


def coingecko_prices(timeout=15):
    return get_json(
        "https://api.coingecko.com/api/v3/simple/price?ids=solana,ethereum"
        "&vs_currencies=usd&include_24hr_change=true",
        timeout,
    )


def polymarket_markets(cfg):
    return polymarket.fetch_markets(cfg, get_json)


class LiveClient:
    def facts(self, market, cfg):
        from . import security
        if market.get("chain") == "solana":
            return security.sol_facts(rugcheck_report(market["token"], cfg.http_timeout))
        raw = goplus(market["chain"], market["token"], cfg.http_timeout)
        if not raw:
            raise RuntimeError("GoPlus har ingen data")
        return security.evm_facts(raw)

    def coingecko(self, cfg):
        return coingecko_prices(cfg.http_timeout)

    def discover(self, cfg):
        found = dex_discovery(cfg.http_timeout)
        errors = found.pop("_errors", [])
        combos = gecko_combos(cfg.chains)
        cursor = 0
        return found, combos, errors, cursor

    def gecko(self, combos, cfg):
        found = gecko_discovery(combos, cfg.http_timeout)
        return found, found.pop("_errors", [])

    def quotes(self, chain, addresses, cfg):
        return dex_tokens(chain, addresses, cfg.http_timeout)

    def polymarket(self, cfg):
        return polymarket_markets(cfg)
