"""Tahmini yükseliş aralığı — garanti değil, ATR + yapı + skor."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import ta

from src.metrics import SymbolMetrics


@dataclass
class PotentialEstimate:
    action: str  # AL | İZLE
    hold_hint: str
    pct_1d_low: float
    pct_1d_high: float
    pct_3d_low: float
    pct_3d_high: float
    label_1d: str
    label_3d: str
    confidence: str
    summary: str


def _atr_pct(df: pd.DataFrame) -> float:
    atr = ta.volatility.AverageTrueRange(
        df["high"], df["low"], df["close"], window=14
    ).average_true_range()
    c = float(df["close"].iloc[-1])
    a = float(atr.iloc[-1])
    if c <= 0 or pd.isna(a):
        return 2.0
    return a / c * 100


def estimate_potential(
    metrics: SymbolMetrics,
    price: float,
    high_24h: float,
    low_24h: float,
    df: pd.DataFrame,
    is_al: bool,
) -> PotentialEstimate:
    """
    1g / 3g tahmini aralık (%).
    Erken birikimde: ATR tabanlı hareket × skor × RVOL, 24s tepe mesafesi ile sınırlı.
    """
    atr_pct = _atr_pct(df)
    room_to_high = (
        max(0.0, (high_24h - price) / price * 100) if high_24h > price else atr_pct * 2
    )
    range_span_pct = (
        (high_24h - low_24h) / price * 100 if high_24h > low_24h else atr_pct * 4
    )

    score_f = metrics.lead_score / 75.0
    vol_f = min(1.35, 0.85 + metrics.volume_ratio * 0.12)
    sq_f = 1.2 if "squeeze" in metrics.leading_signals else 1.0
    obv_f = 1.1 if "obv" in metrics.leading_signals else 1.0

    # 15m ATR → kabaca 1 günlük potansiyel (96×15m) ölçeği, aşırı uçları kırp
    base_1d = atr_pct * 3.2 * score_f * vol_f * sq_f * obv_f
    base_1d = max(1.2, min(base_1d, room_to_high * 0.75, range_span_pct * 0.35, 18.0))

    spread = max(0.8, base_1d * 0.4)
    low_1d = round(max(0.5, base_1d - spread), 1)
    high_1d = round(min(base_1d + spread, room_to_high, 22.0), 1)

    mult_3d = 1.55 if metrics.leading_votes >= 4 else 1.35
    if metrics.ema_bullish:
        mult_3d *= 1.08
    base_3d = base_1d * mult_3d
    base_3d = min(base_3d, room_to_high * 0.92, 35.0)
    spread3 = max(1.2, base_3d * 0.45)
    low_3d = round(max(low_1d, base_3d - spread3), 1)
    high_3d = round(min(base_3d + spread3, room_to_high * 1.05, 40.0), 1)

    if metrics.lead_score >= 72:
        confidence = "iyi"
    elif metrics.lead_score >= 55:
        confidence = "orta"
    else:
        confidence = "düşük"

    action = "AL" if is_al else "İZLE"
    hold = "1–3 gün" if is_al else "izle"

    label_1d = f"+{low_1d}% – +{high_1d}%"
    label_3d = f"+{low_3d}% – +{high_3d}%"
    summary = (
        f"{action}: erken birikim, tahmini 1g {label_1d}, 3g {label_3d} "
        f"(güven {confidence}, garanti değil)"
    )

    return PotentialEstimate(
        action=action,
        hold_hint=hold,
        pct_1d_low=low_1d,
        pct_1d_high=high_1d,
        pct_3d_low=low_3d,
        pct_3d_high=high_3d,
        label_1d=label_1d,
        label_3d=label_3d,
        confidence=confidence,
        summary=summary,
    )
