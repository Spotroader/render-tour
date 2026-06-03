"""Bilgi amaçlı presetler — erken birikim / günlük bekleme."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from src.metrics import SymbolMetrics, is_buy_candidate

PRESET_LABELS = {
    "erken_birikim": "Erken birikim (1–3 gün)",
    "hacim_sessiz": "Hacim sessizce artıyor",
    "asiri_sismiş": "Şişmiş — geç kalma",
}


@dataclass
class Preset:
    id: str
    label: str
    description: str
    color: str
    match: Callable[[SymbolMetrics, dict], bool]


def default_presets() -> list[Preset]:
    return [
        Preset(
            id="erken_birikim",
            label=PRESET_LABELS["erken_birikim"],
            description="RSI 38–52 yükseliyor, 24s tepede değil, hacim öncül + ≥3 onay",
            color="#22c55e",
            match=is_buy_candidate,
        ),
        Preset(
            id="hacim_sessiz",
            label=PRESET_LABELS["hacim_sessiz"],
            description="RVOL yükseliyor ama RSI hâlâ düşük bölgede",
            color="#3b82f6",
            match=lambda m, cfg: m.volume_ratio >= float(cfg.get("volume_surge_ratio", 1.4))
            and m.rsi <= 50
            and "rvol" in m.leading_signals,
        ),
        Preset(
            id="asiri_sismiş",
            label=PRESET_LABELS["asiri_sismiş"],
            description="RSI>55 veya 24s zirveye yakın — listeye alınmaz",
            color="#ef4444",
            match=lambda m, cfg: m.rsi > float(cfg.get("max_rsi_entry", 52))
            or m.range_24h_pct > float(cfg.get("max_range_24h", 0.65)),
        ),
    ]


def apply_presets(
    metrics: SymbolMetrics,
    presets: list[Preset],
    cfg: dict,
    enabled_ids: set[str],
) -> list[str]:
    tags: list[str] = []
    for p in presets:
        if p.id not in enabled_ids:
            continue
        if p.id == "asiri_sismiş":
            continue
        if p.match(metrics, cfg):
            tags.append(p.id)
    metrics.tags = tags
    return tags
