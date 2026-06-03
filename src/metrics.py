"""
Erken birikim fazı — şişmemiş coinler (RSI 38–52, 24s tepede değil).

Öncül set: RVOL · OBV · MFI · Bollinger sıkışma · MACD erken · RSI yükseliş (henüz 60+ değil)
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
import ta

LEADING_NAMES = (
    "rvol",
    "obv",
    "mfi",
    "squeeze",
    "macd_erken",
    "rsi_erken",
)


@dataclass
class SymbolMetrics:
    price: float
    rsi: float
    rsi_prev: float
    mfi: float
    adx: float
    volume_ratio: float
    volume_accel: bool
    price_change_last_pct: float
    price_change_3bar_pct: float
    ema_bullish: bool
    price_above_ema_slow: bool = False
    bb_pct: float = 0.5
    range_24h_pct: float = 0.5
    leading_votes: int = 0
    leading_signals: list[str] = field(default_factory=list)
    lead_score: int = 0
    obv_trend_up: bool = False
    mfi_rising: bool = False
    squeeze_breakout: bool = False
    early_phase: bool = False
    tags: list[str] = field(default_factory=list)
    votes_buy: int = 0
    votes_sell: int = 0
    macd_hist: float = 0.0
    macd_turning_up: bool = False
    # UI uyumluluk
    price_change_5m_pct: float = 0.0
    price_change_15m_pct: float = 0.0


def range_24h_position(price: float, high_24h: float, low_24h: float) -> float:
    span = high_24h - low_24h
    if span <= 0:
        return 0.5
    return max(0.0, min(1.0, (price - low_24h) / span))


def _volume_momentum(vol: pd.Series) -> tuple[float, bool]:
    if len(vol) < 12:
        return 1.0, False
    baseline = float(vol.iloc[-23:-3].mean()) if len(vol) >= 23 else float(vol.iloc[:-3].mean())
    recent = float(vol.iloc[-3:].mean())
    prior3 = float(vol.iloc[-6:-3].mean())
    if baseline <= 0:
        return 1.0, False
    ratio = recent / baseline
    accel = recent > prior3 * 1.08
    return ratio, accel


def _price_turning_up(close: pd.Series) -> bool:
    if len(close) < 5:
        return False
    c0, c3 = float(close.iloc[-1]), float(close.iloc[-4])
    return c0 >= c3 * 1.0005


def _obv_accumulation(close: pd.Series, vol: pd.Series) -> bool:
    if not _price_turning_up(close):
        return False
    obv = ta.volume.OnBalanceVolumeIndicator(close, vol).on_balance_volume()
    if len(obv) < 22:
        return False
    obv_ma = obv.rolling(20).mean()
    cur = float(obv.iloc[-1])
    ma = float(obv_ma.iloc[-1])
    if pd.isna(ma):
        return False
    return cur > ma and cur > float(obv.iloc[-5])


def _mfi_early(
    high: pd.Series, low: pd.Series, close: pd.Series, vol: pd.Series, max_mfi: float
) -> tuple[float, bool]:
    mfi_s = ta.volume.MFIIndicator(high, low, close, vol, window=14).money_flow_index()
    mfi = float(mfi_s.iloc[-1])
    if pd.isna(mfi):
        return 50.0, False
    rising = mfi > float(mfi_s.iloc[-4])
    # Para girişi başlıyor ama henüz şişmemiş (60+ değil)
    ok = rising and 40 <= mfi <= max_mfi
    return round(mfi, 1), ok


def _squeeze_early(
    high: pd.Series, low: pd.Series, close: pd.Series, vol: pd.Series, bb_pct: float
) -> bool:
    bb = ta.volatility.BollingerBands(close, window=20, window_dev=2)
    width = (bb.bollinger_hband() - bb.bollinger_lband()) / bb.bollinger_mavg().replace(0, pd.NA)
    if len(width.dropna()) < 15:
        return False
    w = width.dropna()
    tight = float(w.iloc[-6:-1].mean())
    expanding = float(w.iloc[-1]) > tight * 1.04
    vol_ok = float(vol.iloc[-3:].mean()) > float(vol.iloc[-21:-3].mean()) * 1.1
    # Orta/alt banttan kalkış — üst bantta değil
    return expanding and vol_ok and 0.25 <= bb_pct <= 0.62


def _macd_early(close: pd.Series, rsi: float, max_rsi: float) -> tuple[float, bool]:
    if rsi > max_rsi:
        return 0.0, False
    macd = ta.trend.MACD(close)
    hist = macd.macd_diff()
    if len(hist) < 4:
        return 0.0, False
    h0, h1, h2 = float(hist.iloc[-1]), float(hist.iloc[-2]), float(hist.iloc[-3])
    cross = h2 <= 0 < h0
    accel = h0 > h1 >= h2
    return round(h0, 6), cross or accel


def _rsi_early(rsi: float, rsi_prev: float, min_r: float, max_r: float) -> bool:
    """RSI yükseliyor ama henüz 'şişmiş' bölgede değil."""
    return min_r <= rsi <= max_r and rsi >= rsi_prev + 0.5


def compute_metrics(
    df: pd.DataFrame,
    volume_surge_ratio: float = 1.4,
    max_rsi: float = 52.0,
    max_mfi: float = 58.0,
    range_24h_pct: float = 0.5,
) -> SymbolMetrics | None:
    if len(df) < 40:
        return None

    close = df["close"]
    high = df["high"]
    low = df["low"]
    vol = df["volume"]
    c = float(close.iloc[-1])

    rsi_s = ta.momentum.RSIIndicator(close, window=14).rsi()
    rsi = float(rsi_s.iloc[-1])
    rsi_prev = float(rsi_s.iloc[-6]) if len(rsi_s) >= 6 else rsi

    adx_s = ta.trend.ADXIndicator(high, low, close, window=14).adx()
    adx = float(adx_s.iloc[-1]) if not pd.isna(adx_s.iloc[-1]) else 0.0

    ema_f = ta.trend.EMAIndicator(close, window=9).ema_indicator()
    ema_s = ta.trend.EMAIndicator(close, window=21).ema_indicator()
    ema_bullish = float(ema_f.iloc[-1]) > float(ema_s.iloc[-1])
    es = float(ema_s.iloc[-1])
    price_above_slow = c > es

    bb = ta.volatility.BollingerBands(close, window=20, window_dev=2)
    lb = float(bb.bollinger_lband().iloc[-1])
    hb = float(bb.bollinger_hband().iloc[-1])
    bb_pct = (c - lb) / (hb - lb) if hb > lb else 0.5

    vol_ratio, vol_accel = _volume_momentum(vol)

    p1 = float(close.iloc[-2])
    p3 = float(close.iloc[-4]) if len(close) >= 4 else p1
    ch1 = ((c - p1) / p1 * 100) if p1 else 0.0
    ch3 = ((c - p3) / p3 * 100) if p3 else 0.0

    signals: list[str] = []
    if vol_ratio >= volume_surge_ratio and (vol_accel or vol_ratio >= volume_surge_ratio * 1.2):
        signals.append("rvol")
    if _obv_accumulation(close, vol):
        signals.append("obv")

    mfi, mfi_ok = _mfi_early(high, low, close, vol, max_mfi)
    if mfi_ok:
        signals.append("mfi")

    if _squeeze_early(high, low, close, vol, bb_pct):
        signals.append("squeeze")

    mh, macd_ok = _macd_early(close, rsi, max_rsi)
    if macd_ok and vol_ratio >= 1.15:
        signals.append("macd_erken")

    if _rsi_early(rsi, rsi_prev, 38, max_rsi):
        signals.append("rsi_erken")

    leading_votes = len(signals)

    lead_score = (
        leading_votes * 16
        + int(min(vol_ratio, 3) * 7)
        + (12 if "rsi_erken" in signals else 0)
        + (10 if 42 <= rsi <= 50 else 0)
        + (8 if range_24h_pct < 0.55 else 0)
        - (25 if rsi > 55 else 0)
        - (20 if rsi > 52 else 0)
        - (15 if range_24h_pct > 0.65 else 0)
        - (12 if bb_pct > 0.7 else 0)
    )
    lead_score = max(0, min(100, lead_score))

    return SymbolMetrics(
        price=c,
        rsi=round(rsi, 1),
        rsi_prev=round(rsi_prev, 1),
        mfi=mfi,
        adx=round(adx, 1),
        volume_ratio=round(vol_ratio, 2),
        volume_accel=vol_accel,
        price_change_last_pct=round(ch1, 2),
        price_change_3bar_pct=round(ch3, 2),
        price_change_5m_pct=round(ch1, 2),
        price_change_15m_pct=round(ch3, 2),
        ema_bullish=ema_bullish,
        price_above_ema_slow=price_above_slow,
        bb_pct=round(bb_pct, 3),
        range_24h_pct=round(range_24h_pct, 3),
        leading_votes=leading_votes,
        leading_signals=signals,
        lead_score=lead_score,
        obv_trend_up="obv" in signals,
        mfi_rising=mfi_ok,
        squeeze_breakout="squeeze" in signals,
        votes_buy=leading_votes,
        macd_hist=mh,
        macd_turning_up=macd_ok,
    )


def is_early_phase(
    metrics: SymbolMetrics,
    change_pct_24h: float,
    cfg: dict,
) -> bool:
    """Şişmemiş + günlük bekleme için uygun zemin."""
    min_rsi = float(cfg.get("min_rsi_entry", 38))
    max_rsi = float(cfg.get("max_rsi_entry", 52))
    max_range = float(cfg.get("max_range_24h", 0.65))
    max_ch24 = float(cfg.get("max_change_24h", 8.0))
    min_ch24 = float(cfg.get("min_change_24h", -8.0))
    max_mfi = float(cfg.get("max_mfi_entry", 58))

    if not (min_rsi <= metrics.rsi <= max_rsi):
        return False
    if metrics.rsi < metrics.rsi_prev + 0.5:
        return False
    if metrics.range_24h_pct > max_range:
        return False
    if change_pct_24h > max_ch24 or change_pct_24h < min_ch24:
        return False
    if metrics.mfi > max_mfi:
        return False
    if metrics.bb_pct > float(cfg.get("max_bb_pct", 0.68)):
        return False
    return True


def is_buy_candidate(
    metrics: SymbolMetrics,
    cfg: dict,
    change_pct_24h: float = 0.0,
) -> bool:
    """Erken birikim + öncül onay — 60+ RSI'lı şişmiş coinler elenir."""
    if not is_early_phase(metrics, change_pct_24h, cfg):
        return False

    min_votes = int(cfg.get("min_leading_votes", 3))
    min_rvol = float(cfg.get("volume_surge_ratio", 1.4))
    require_rsi_signal = bool(cfg.get("require_rsi_erken", True))

    sig = set(metrics.leading_signals)
    if require_rsi_signal and "rsi_erken" not in sig:
        return False
    if metrics.leading_votes < min_votes:
        return False
    if metrics.volume_ratio < min_rvol:
        return False
    if metrics.price_change_3bar_pct < float(cfg.get("min_3bar_change", -1.0)):
        return False
    # Hacim + para akışı (en az biri)
    if not (sig & {"rvol", "obv", "mfi"}):
        return False

    # Tam trend şart değil — erken fazda EMA henüz kesişmemiş olabilir
    trend_ok = (
        metrics.ema_bullish
        or metrics.price_above_ema_slow
        or ("rsi_erken" in sig and "obv" in sig)
        or ("rsi_erken" in sig and "rvol" in sig and metrics.rsi < 50)
    )
    return trend_ok
