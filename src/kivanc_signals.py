"""
Kıvanç Özbilgiç tarzı indikatörlerin açık kaynak eşdeğerleri.

Kaynaklar (Pine açık / matematik aynı):
- SuperTrend (ATR + MA) — TradingView topluluğu, PMax'in atası
- TTM Squeeze (LazyBear / John Carter) — BB içinde KC = sıkışma, çıkış = patlama
- QQE (Qualitative Quantitative Estimation) — RSI + ATR bantları (basitleştirilmiş)

Ücretli kapalı scriptler "crack" edilmez; mantık bu formüllerle yeniden kurulur.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import ta

KIVANC_NAMES = ("supertrend", "squeeze_fire", "qqe")


def _supertrend_bull_series(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 10,
    multiplier: float = 3.0,
) -> pd.Series:
    """TradingView SuperTrend yönü: True = yükseliş trendi."""
    atr = ta.volatility.AverageTrueRange(
        high, low, close, window=period
    ).average_true_range()
    hl2 = (high + low) / 2
    basic_ub = hl2 + multiplier * atr
    basic_lb = hl2 - multiplier * atr

    final_ub = basic_ub.copy()
    final_lb = basic_lb.copy()
    for i in range(1, len(close)):
        if basic_ub.iloc[i] < final_ub.iloc[i - 1] or close.iloc[i - 1] > final_ub.iloc[i - 1]:
            final_ub.iloc[i] = basic_ub.iloc[i]
        else:
            final_ub.iloc[i] = final_ub.iloc[i - 1]
        if basic_lb.iloc[i] > final_lb.iloc[i - 1] or close.iloc[i - 1] < final_lb.iloc[i - 1]:
            final_lb.iloc[i] = basic_lb.iloc[i]
        else:
            final_lb.iloc[i] = final_lb.iloc[i - 1]

    uptrend = pd.Series(True, index=close.index)
    for i in range(1, len(close)):
        if close.iloc[i] > final_ub.iloc[i - 1]:
            uptrend.iloc[i] = True
        elif close.iloc[i] < final_lb.iloc[i - 1]:
            uptrend.iloc[i] = False
        else:
            uptrend.iloc[i] = uptrend.iloc[i - 1]
    return uptrend


def supertrend_bull(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> bool:
    up = _supertrend_bull_series(df["high"], df["low"], df["close"], period, mult)
    return bool(up.iloc[-1])


def _ttm_squeeze_on(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    length: int = 20,
    bb_mult: float = 2.0,
    kc_mult: float = 1.5,
) -> pd.Series:
    mid = close.rolling(length).mean()
    std = close.rolling(length).std()
    bb_u = mid + bb_mult * std
    bb_l = mid - bb_mult * std

    tr = ta.volatility.AverageTrueRange(high, low, close, window=length).average_true_range()
    kc_u = mid + kc_mult * tr
    kc_l = mid - kc_mult * tr

    return (bb_u < kc_u) & (bb_l > kc_l)


def squeeze_fire_bull(df: pd.DataFrame) -> bool:
    """Sıkışma bitti + yukarı momentum (LazyBear squeeze mantığı)."""
    if len(df) < 25:
        return False
    sq = _ttm_squeeze_on(df["high"], df["low"], df["close"])
    if sq.isna().iloc[-1]:
        return False
    was_on = bool(sq.iloc[-3]) or bool(sq.iloc[-2])
    now_off = not bool(sq.iloc[-1])
    if not (was_on and now_off):
        return False
    # Momentum: son 12 bar linear reg slope pozitif
    y = df["close"].iloc[-12:].values.astype(float)
    x = np.arange(len(y))
    slope = np.polyfit(x, y, 1)[0]
    return slope > 0


def qqe_bullish(df: pd.DataFrame, max_rsi: float = 52.0) -> bool:
    """
    QQE basitleştirilmiş: çift yumuşatılmış RSI, fast > slow, henüz aşırı alım değil.
    (Tam QQE ATR bantları yerine erken faz proxy.)
    """
    if len(df) < 30:
        return False
    rsi = ta.momentum.RSIIndicator(df["close"], window=14).rsi()
    fast = rsi.ewm(span=5, adjust=False).mean()
    slow = rsi.ewm(span=10, adjust=False).mean()
    r = float(rsi.iloc[-1])
    return (
        float(fast.iloc[-1]) > float(slow.iloc[-1])
        and r < max_rsi
        and r > 35
    )


def kivanc_votes(df: pd.DataFrame, max_rsi: float = 52.0) -> tuple[int, list[str]]:
    signals: list[str] = []
    if supertrend_bull(df):
        signals.append("supertrend")
    if squeeze_fire_bull(df):
        signals.append("squeeze_fire")
    if qqe_bullish(df, max_rsi):
        signals.append("qqe")
    return len(signals), signals
