"""Erken birikim tarayıcı — şişmemiş, günlük potansiyel (bilgi)."""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from src.market_data import fetch_klines_batch, fetch_usdt_tickers
from src.al_gate import passes_al_listing
from src.kivanc_signals import KIVANC_NAMES
from src.metrics import LEADING_NAMES, compute_metrics, range_24h_position
from src.potential import estimate_potential
from src.signal_tracker import signal_tracker


def _warn_label(m, change_24h: float, cfg: dict) -> str:
    max_rsi = float(cfg.get("max_rsi_entry", 52))
    if m.rsi > max_rsi - 3:
        return "RSI yüksek"
    if m.range_24h_pct > 0.6:
        return "24s zirveye yakın"
    if change_24h > 6:
        return "24s şişmiş"
    if m.leading_votes >= 4 and m.rsi < 48:
        return "erken ✓"
    return ""


@dataclass
class ScanConfig:
    interval_sec: int = 10
    top_n_by_volume: int = 80
    kline_interval: str = "15m"
    kline_limit: int = 80
    min_quote_volume_24h: float = 3_000_000
    min_leading_votes: int = 3
    volume_surge_ratio: float = 1.25
    min_rsi_entry: float = 38.0
    max_rsi_entry: float = 52.0
    max_mfi_entry: float = 58.0
    max_range_24h: float = 0.65
    max_change_24h: float = 8.0
    min_change_24h: float = -8.0
    max_bb_pct: float = 0.68
    min_3bar_change: float = -1.0
    require_rsi_erken: bool = True
    min_kivanc_votes: int = 2
    only_buy_candidates: bool = True


@dataclass
class CoinScanRow:
    symbol: str
    base: str
    price: float
    change_pct_24h: float
    quote_volume_24h: float
    rsi: float
    rsi_prev: float
    mfi: float
    range_24h_pct: float
    volume_ratio: float
    volume_accel: bool
    leading_votes: int
    leading_signals: list[str]
    lead_score: int
    price_change_5m_pct: float
    price_change_15m_pct: float
    kivanc_signals: list[str]
    all_signals: list[str]
    warn: str
    action: str
    hold_hint: str
    potential_1d: str
    potential_3d: str
    confidence: str
    summary: str


class MarketScanner:
    def __init__(self, config: ScanConfig | None = None):
        self.config = config or ScanConfig()
        self._lock = asyncio.Lock()
        self._running = False
        self.last_scan_at: float | None = None
        self.last_duration_ms: int = 0
        self.last_error: str | None = None
        self.rows: list[dict[str, Any]] = []
        self.tickers_meta: dict[str, Any] = {}
    def _preset_cfg(self) -> dict:
        c = self.config
        return {
            "min_leading_votes": c.min_leading_votes,
            "volume_surge_ratio": c.volume_surge_ratio,
            "min_rsi_entry": c.min_rsi_entry,
            "max_rsi_entry": c.max_rsi_entry,
            "max_mfi_entry": c.max_mfi_entry,
            "max_range_24h": c.max_range_24h,
            "max_change_24h": c.max_change_24h,
            "min_change_24h": c.min_change_24h,
            "max_bb_pct": c.max_bb_pct,
            "min_3bar_change": c.min_3bar_change,
            "require_rsi_erken": c.require_rsi_erken,
            "min_kivanc_votes": c.min_kivanc_votes,
        }

    def update_config(self, data: dict[str, Any]) -> None:
        for key, val in data.items():
            if hasattr(self.config, key):
                setattr(self.config, key, val)
        if "min_kivanc_votes" in data:
            self.config.min_kivanc_votes = int(data["min_kivanc_votes"])
        if "min_buy_votes" in data:
            self.config.min_leading_votes = int(data["min_buy_votes"])

    async def run_loop(self) -> None:
        self._running = True
        while self._running:
            t0 = time.monotonic()
            try:
                await self.scan_once()
                self.last_error = None
            except Exception as e:
                self.last_error = str(e)
            wait = max(1.0, self.config.interval_sec - (time.monotonic() - t0))
            await asyncio.sleep(wait)

    def stop(self) -> None:
        self._running = False

    async def scan_once(self) -> list[dict[str, Any]]:
        cfg = self.config
        preset_cfg = self._preset_cfg()

        async with httpx.AsyncClient() as client:
            tickers = await fetch_usdt_tickers(client)

        filtered = [
            t
            for t in tickers
            if t["quote_volume_24h"] >= cfg.min_quote_volume_24h
        ][: cfg.top_n_by_volume]

        symbols = [t["symbol"] for t in filtered]
        tmap = {t["symbol"]: t for t in filtered}

        klines = await fetch_klines_batch(
            symbols,
            interval=cfg.kline_interval,
            limit=cfg.kline_limit,
        )
        self.last_duration_ms = 0  # set below if needed

        results: list[CoinScanRow] = []
        for sym, df in klines.items():
            meta = tmap.get(sym)
            if not meta:
                continue

            rpos = range_24h_position(
                meta["price"], meta["high_24h"], meta["low_24h"]
            )
            m = compute_metrics(
                df,
                volume_surge_ratio=cfg.volume_surge_ratio,
                max_rsi=cfg.max_rsi_entry,
                max_mfi=cfg.max_mfi_entry,
                range_24h_pct=rpos,
            )
            if not m:
                continue
            m.range_24h_pct = rpos
            m.early_phase = True

            ch24 = float(meta["change_pct"])
            ok_al, all_sigs = passes_al_listing(
                m,
                df,
                preset_cfg,
                ch24,
                meta["base"],
                meta["price"],
            )
            if not ok_al:
                continue

            kiv_sigs = [s for s in all_sigs if s in KIVANC_NAMES]
            pot = estimate_potential(
                m,
                meta["price"],
                meta["high_24h"],
                meta["low_24h"],
                df,
                is_al=True,
            )

            results.append(
                CoinScanRow(
                    symbol=sym,
                    base=meta["base"],
                    price=meta["price"],
                    change_pct_24h=ch24,
                    quote_volume_24h=meta["quote_volume_24h"],
                    rsi=m.rsi,
                    rsi_prev=m.rsi_prev,
                    mfi=m.mfi,
                    range_24h_pct=m.range_24h_pct,
                    volume_ratio=m.volume_ratio,
                    volume_accel=m.volume_accel,
                    leading_votes=m.leading_votes,
                    leading_signals=[s for s in all_sigs if s not in KIVANC_NAMES],
                    lead_score=m.lead_score,
                    price_change_5m_pct=m.price_change_last_pct,
                    price_change_15m_pct=m.price_change_3bar_pct,
                    kivanc_signals=kiv_sigs,
                    all_signals=all_sigs,
                    warn=_warn_label(m, ch24, preset_cfg),
                    action=pot.action,
                    hold_hint=pot.hold_hint,
                    potential_1d=pot.label_1d,
                    potential_3d=pot.label_3d,
                    confidence=pot.confidence,
                    summary=pot.summary,
                )
            )

        results.sort(key=lambda r: (-r.lead_score, -r.leading_votes, r.rsi))

        row_dicts = [asdict(r) for r in results]
        prices = {sym: tmap[sym]["price"] for sym in tmap}
        await signal_tracker.process_scan(row_dicts, prices)

        async with self._lock:
            self.rows = row_dicts
            self.last_scan_at = time.time()
            self.tickers_meta = {
                "scanned": len(symbols),
                "matched": len(results),
                "mode": "erken_birikim",
                "leading_indicators": list(LEADING_NAMES),
                "kivanc_indicators": list(KIVANC_NAMES),
            }

        return self.rows

    async def get_state(self) -> dict[str, Any]:
        async with self._lock:
            tracking = signal_tracker.get_state()
            return {
                "config": asdict(self.config),
                "last_scan_at": self.last_scan_at,
                "last_duration_ms": self.last_duration_ms,
                "last_error": self.last_error,
                "meta": self.tickers_meta,
                "rows": list(self.rows),
                "tracking": tracking,
                "disclaimer": (
                    "Listede yalnızca tam AL. Doğrulama sekmesi giriş sonrası fiyatı izler; "
                    "isabet/sahte etiketleri istatistik içindir, garanti değildir."
                ),
            }
