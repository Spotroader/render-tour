"""Özelleştirilebilir teknik indikatörler ve sinyal üretimi."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

import pandas as pd
import ta


class Signal(str, Enum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"


@dataclass
class IndicatorVote:
    name: str
    signal: Signal
    detail: str


def _rsi_vote(df: pd.DataFrame, cfg: dict) -> IndicatorVote | None:
    if not cfg.get("enabled", True):
        return None
    period = int(cfg.get("period", 14))
    rsi = ta.momentum.RSIIndicator(df["close"], window=period).rsi()
    last = float(rsi.iloc[-1])
    oversold = float(cfg.get("oversold", 30))
    overbought = float(cfg.get("overbought", 70))
    if last < oversold:
        return IndicatorVote("rsi", Signal.BUY, f"RSI={last:.1f} < {oversold}")
    if last > overbought:
        return IndicatorVote("rsi", Signal.SELL, f"RSI={last:.1f} > {overbought}")
    return IndicatorVote("rsi", Signal.HOLD, f"RSI={last:.1f}")


def _ema_cross_vote(df: pd.DataFrame, cfg: dict) -> IndicatorVote | None:
    if not cfg.get("enabled", True):
        return None
    fast = int(cfg.get("fast", 9))
    slow = int(cfg.get("slow", 21))
    ema_f = ta.trend.EMAIndicator(df["close"], window=fast).ema_indicator()
    ema_s = ta.trend.EMAIndicator(df["close"], window=slow).ema_indicator()
    prev_f, prev_s = float(ema_f.iloc[-2]), float(ema_s.iloc[-2])
    cur_f, cur_s = float(ema_f.iloc[-1]), float(ema_s.iloc[-1])
    if prev_f <= prev_s and cur_f > cur_s:
        return IndicatorVote("ema_cross", Signal.BUY, f"EMA{fast} yukarı kesti EMA{slow}")
    if prev_f >= prev_s and cur_f < cur_s:
        return IndicatorVote("ema_cross", Signal.SELL, f"EMA{fast} aşağı kesti EMA{slow}")
    return IndicatorVote("ema_cross", Signal.HOLD, f"EMA{fast}/{slow} nötr")


def _macd_vote(df: pd.DataFrame, cfg: dict) -> IndicatorVote | None:
    if not cfg.get("enabled", True):
        return None
    macd = ta.trend.MACD(
        df["close"],
        window_fast=int(cfg.get("fast", 12)),
        window_slow=int(cfg.get("slow", 26)),
        window_sign=int(cfg.get("signal", 9)),
    )
    hist = macd.macd_diff()
    if float(hist.iloc[-2]) <= 0 < float(hist.iloc[-1]):
        return IndicatorVote("macd", Signal.BUY, "MACD histogram pozitife döndü")
    if float(hist.iloc[-2]) >= 0 > float(hist.iloc[-1]):
        return IndicatorVote("macd", Signal.SELL, "MACD histogram negatife döndü")
    return IndicatorVote("macd", Signal.HOLD, f"hist={float(hist.iloc[-1]):.4f}")


def _bollinger_vote(df: pd.DataFrame, cfg: dict) -> IndicatorVote | None:
    if not cfg.get("enabled", False):
        return None
    bb = ta.volatility.BollingerBands(
        df["close"],
        window=int(cfg.get("period", 20)),
        window_dev=float(cfg.get("std", 2)),
    )
    close = float(df["close"].iloc[-1])
    low = float(bb.bollinger_lband().iloc[-1])
    high = float(bb.bollinger_hband().iloc[-1])
    if close <= low:
        return IndicatorVote("bollinger", Signal.BUY, "Fiyat alt banda dokundu")
    if close >= high:
        return IndicatorVote("bollinger", Signal.SELL, "Fiyat üst banda dokundu")
    return IndicatorVote("bollinger", Signal.HOLD, "Bant içinde")


def compute_votes(df: pd.DataFrame, indicator_cfg: dict[str, Any]) -> list[IndicatorVote]:
    """OHLCV DataFrame üzerinde tüm aktif indikatörlerden oy topla."""
    indicators = indicator_cfg.get("indicators", indicator_cfg)
    votes: list[IndicatorVote] = []
    for fn, key in (
        (_rsi_vote, "rsi"),
        (_ema_cross_vote, "ema_cross"),
        (_macd_vote, "macd"),
        (_bollinger_vote, "bollinger"),
    ):
        cfg = indicators.get(key, {})
        v = fn(df, cfg)
        if v:
            votes.append(v)
    return votes


def aggregate_signal(
    votes: list[IndicatorVote],
    min_confirmations: int = 2,
    allow_short: bool = False,
) -> tuple[Signal, list[IndicatorVote]]:
    buys = [v for v in votes if v.signal == Signal.BUY]
    sells = [v for v in votes if v.signal == Signal.SELL]
    if len(buys) >= min_confirmations:
        return Signal.BUY, buys
    if allow_short and len(sells) >= min_confirmations:
        return Signal.SELL, sells
    if not allow_short and len(sells) >= min_confirmations:
        return Signal.SELL, sells
    return Signal.HOLD, votes
