"""Binance public market data — API key gerekmez."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pandas as pd

from src.stablecoins import is_stable_or_excluded_base

BINANCE_API = "https://api.binance.com/api/v3"


async def fetch_usdt_tickers(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    r = await client.get(f"{BINANCE_API}/ticker/24hr")
    r.raise_for_status()
    rows = r.json()
    out: list[dict[str, Any]] = []
    for t in rows:
        sym = t["symbol"]
        if not sym.endswith("USDT"):
            continue
        qv = float(t.get("quoteVolume", 0))
        if qv <= 0:
            continue
        base = sym.replace("USDT", "")
        price = float(t["lastPrice"])
        if is_stable_or_excluded_base(base, price):
            continue
        out.append(
            {
                "symbol": sym,
                "base": base,
                "price": price,
                "change_pct": float(t["priceChangePercent"]),
                "quote_volume_24h": qv,
                "high_24h": float(t["highPrice"]),
                "low_24h": float(t["lowPrice"]),
            }
        )
    out.sort(key=lambda x: x["quote_volume_24h"], reverse=True)
    return out


async def fetch_klines(
    client: httpx.AsyncClient,
    symbol: str,
    interval: str = "5m",
    limit: int = 60,
) -> pd.DataFrame | None:
    try:
        r = await client.get(
            f"{BINANCE_API}/klines",
            params={"symbol": symbol, "interval": interval, "limit": limit},
            timeout=15.0,
        )
        if r.status_code != 200:
            return None
        raw = r.json()
        if not raw:
            return None
        df = pd.DataFrame(
            raw,
            columns=[
                "timestamp",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "close_time",
                "quote_volume",
                "trades",
                "taker_buy_base",
                "taker_buy_quote",
                "ignore",
            ],
        )
        for col in ("open", "high", "low", "close", "volume", "quote_volume"):
            df[col] = df[col].astype(float)
        return df
    except (httpx.HTTPError, ValueError, KeyError):
        return None


async def fetch_klines_batch(
    symbols: list[str],
    interval: str = "5m",
    limit: int = 60,
    concurrency: int = 12,
) -> dict[str, pd.DataFrame]:
    sem = asyncio.Semaphore(concurrency)
    results: dict[str, pd.DataFrame] = {}

    async with httpx.AsyncClient() as client:

        async def one(sym: str) -> None:
            async with sem:
                df = await fetch_klines(client, sym, interval, limit)
                if df is not None and len(df) >= 30:
                    results[sym] = df

        await asyncio.gather(*[one(s) for s in symbols])

    return results
