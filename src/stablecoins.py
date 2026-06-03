"""Stablecoin, fiat peg ve işlem dışı bazlar."""

from __future__ import annotations

STABLE_BASES = frozenset(
    {
        "USDT",
        "USDC",
        "FDUSD",
        "USD1",
        "DAI",
        "TUSD",
        "BUSD",
        "USDP",
        "USDE",
        "BFUSD",
        "XUSD",
        "USDS",
        "USDD",
        "PYUSD",
        "FRAX",
        "LUSD",
        "GUSD",
        "SUSD",
        "CUSDT",
        "USTC",
        "EUR",
        "EURI",
        "AEUR",
        "EURS",
        "GBP",
        "TRY",
        "BIDR",
        "IDRT",
        "UAH",
        "NGN",
        "PLN",
        "RON",
        "VAI",
        "MIM",
    }
)

# Kaldıraçlı token türevleri
EXCLUDED_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")


def is_stable_or_excluded_base(base: str, price: float) -> bool:
    b = base.upper()
    if b in STABLE_BASES:
        return True
    for suf in EXCLUDED_SUFFIXES:
        if b.endswith(suf) and len(b) > len(suf):
            return True
    if b.endswith("USD") and b not in ("BTC",) and 0.94 < price < 1.06:
        return True
    return False


# geriye uyumluluk
is_stablecoin_pair = is_stable_or_excluded_base
