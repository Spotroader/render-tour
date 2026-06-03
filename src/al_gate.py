"""AL listesi kapısı — kriter tamam değilse listeye girmez."""

from __future__ import annotations

import pandas as pd

from src.kivanc_signals import kivanc_votes
from src.metrics import SymbolMetrics, is_buy_candidate
from src.stablecoins import is_stable_or_excluded_base


def passes_al_listing(
    metrics: SymbolMetrics,
    df: pd.DataFrame,
    cfg: dict,
    change_pct_24h: float,
    base: str,
    price: float,
) -> tuple[bool, list[str]]:
    """
    True ise tabloda AL görünür.
    Stable, şişmiş, eksik öncül veya Kıvanç onayı yok → False.
    """
    if is_stable_or_excluded_base(base, price):
        return False, []

    if not is_buy_candidate(metrics, cfg, change_pct_24h=change_pct_24h):
        return False, []

    kiv_count, kiv_sigs = kivanc_votes(df, max_rsi=float(cfg.get("max_rsi_entry", 52)))
    min_kiv = int(cfg.get("min_kivanc_votes", 2))
    if kiv_count < min_kiv:
        return False, []

    combined = list(dict.fromkeys(metrics.leading_signals + kiv_sigs))
    return True, combined
