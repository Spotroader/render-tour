"""
AL listesine giren coinleri kaydeder; sonradan fiyatla doğrular.

Sahte / isabet ayrımı (bilgi amaçlı, garanti değil):
- MFE: girişten sonra görülen en yüksek kâr %
- MAE: girişten sonra görülen en derin düşüş %
- 24s sonra: +1.5% üzeri → erken isabet; -3% altı → erken sahte
- 72s sonra: +3% üzeri → 3g isabet; -5% altı → 3g sahte
- Arada → zayıf / belirsiz
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
JOURNAL_FILE = DATA_DIR / "signal_journal.jsonl"

HIT_1D_PCT = 1.5
FAKE_1D_PCT = -3.0
HIT_3D_PCT = 3.0
FAKE_3D_PCT = -5.0
SEC_1D = 86400
SEC_3D = 259200
REENTRY_COOLDOWN_SEC = 6 * 3600


@dataclass
class SignalOutcome:
    status: str = "pending"  # pending | hit | fake | weak | mixed
    change_now_pct: float = 0.0
    mfe_pct: float = 0.0
    mae_pct: float = 0.0
    change_1d_pct: float | None = None
    change_3d_pct: float | None = None
    verdict: str = ""
    verdict_tr: str = ""


@dataclass
class SignalRecord:
    id: str
    symbol: str
    base: str
    entered_at: float
    entry_price: float
    lead_score: int
    confidence: str
    potential_1d: str
    potential_3d: str
    leading_signals: list[str]
    kivanc_signals: list[str]
    rsi: float
    left_list_at: float | None = None
    last_seen_at: float = 0.0
    closed_at: float | None = None
    outcome: SignalOutcome = field(default_factory=SignalOutcome)


def _pct_change(entry: float, current: float) -> float:
    if entry <= 0:
        return 0.0
    return (current - entry) / entry * 100


def _verdict_from_metrics(
    age_sec: float,
    change_now: float,
    mfe: float,
    mae: float,
) -> tuple[str, str, str]:
    """status, verdict code, Turkish label."""
    if age_sec < SEC_1D:
        if mae <= FAKE_1D_PCT:
            return "fake", "early_dump", "Erken çöküş (sahte aday)"
        if mfe >= HIT_1D_PCT:
            return "hit", "early_pop", "Erken yükseliş"
        return "pending", "watching", "İzleniyor (<24s)"

    ch = change_now
    if age_sec >= SEC_3D:
        if ch >= HIT_3D_PCT or mfe >= HIT_3D_PCT:
            return "hit", "hit_3d", "3g isabet"
        if ch <= FAKE_3D_PCT or mae <= FAKE_3D_PCT:
            return "fake", "fake_3d", "3g sahte"
        if FAKE_1D_PCT < ch < HIT_1D_PCT:
            return "weak", "flat_3d", "3g zayıf / yatay"
        return "mixed", "mixed_3d", "3g karışık"

    # 1g–3g arası
    if ch >= HIT_1D_PCT or mfe >= HIT_1D_PCT:
        return "hit", "hit_1d", "1g isabet (3g bekleniyor)"
    if ch <= FAKE_1D_PCT or mae <= FAKE_1D_PCT:
        return "fake", "fake_1d", "1g sahte"
    return "pending", "day1_wait", "1g doldu, 3g bekleniyor"


class SignalTracker:
    def __init__(self) -> None:
        self._records: dict[str, SignalRecord] = {}
        self._by_symbol: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not JOURNAL_FILE.exists():
            return
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        latest_open: dict[str, SignalRecord] = {}
        for line in JOURNAL_FILE.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            rec = _record_from_dict(raw)
            if rec.closed_at:
                continue
            prev = latest_open.get(rec.symbol)
            if not prev or rec.entered_at > prev.entered_at:
                latest_open[rec.symbol] = rec
        self._records = {r.id: r for r in latest_open.values()}
        self._by_symbol = {r.symbol: r.id for r in latest_open.values()}

    def _append(self, rec: SignalRecord) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with JOURNAL_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(_record_to_dict(rec), ensure_ascii=False) + "\n")

    def _close_record(self, rec: SignalRecord) -> None:
        rec.closed_at = time.time()
        self._append(rec)
        self._records.pop(rec.id, None)
        if self._by_symbol.get(rec.symbol) == rec.id:
            del self._by_symbol[rec.symbol]

    async def process_scan(
        self,
        rows: list[dict[str, Any]],
        prices: dict[str, float],
    ) -> None:
        now = time.time()
        current_symbols = {r["symbol"] for r in rows}

        for row in rows:
            sym = row["symbol"]
            price = prices.get(sym) or row.get("price")
            if not price:
                continue

            existing_id = self._by_symbol.get(sym)
            if existing_id and existing_id in self._records:
                rec = self._records[existing_id]
                rec.last_seen_at = now
                self._update_price(rec, float(price), now)
                continue

            last_closed = self._last_closed_for_symbol(sym)
            if last_closed and (now - last_closed) < REENTRY_COOLDOWN_SEC:
                continue

            rec = SignalRecord(
                id=str(uuid.uuid4())[:8],
                symbol=sym,
                base=row.get("base", sym.replace("USDT", "")),
                entered_at=now,
                entry_price=float(price),
                lead_score=int(row.get("lead_score", 0)),
                confidence=str(row.get("confidence", "")),
                potential_1d=str(row.get("potential_1d", "")),
                potential_3d=str(row.get("potential_3d", "")),
                leading_signals=list(row.get("leading_signals", [])),
                kivanc_signals=list(row.get("kivanc_signals", [])),
                rsi=float(row.get("rsi", 0)),
                last_seen_at=now,
            )
            self._records[rec.id] = rec
            self._by_symbol[sym] = rec.id
            self._append(rec)

        for rec_id, rec in list(self._records.items()):
            if rec.symbol not in current_symbols:
                if rec.left_list_at is None:
                    rec.left_list_at = now
            px = prices.get(rec.symbol)
            if px:
                self._update_price(rec, float(px), now)
            age = now - rec.entered_at
            if age >= SEC_3D and rec.outcome.status in ("hit", "fake", "weak", "mixed"):
                self._close_record(rec)

    def _last_closed_for_symbol(self, symbol: str) -> float | None:
        if not JOURNAL_FILE.exists():
            return None
        last = None
        for line in JOURNAL_FILE.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            if raw.get("symbol") == symbol and raw.get("closed_at"):
                last = float(raw["closed_at"])
        return last

    def _update_price(self, rec: SignalRecord, price: float, now: float) -> None:
        ch = _pct_change(rec.entry_price, price)
        o = rec.outcome
        o.change_now_pct = round(ch, 2)
        o.mfe_pct = round(max(o.mfe_pct, ch), 2)
        o.mae_pct = round(min(o.mae_pct, ch), 2)
        age = now - rec.entered_at
        if age >= SEC_1D:
            o.change_1d_pct = ch
        if age >= SEC_3D:
            o.change_3d_pct = ch
        status, code, label = _verdict_from_metrics(age, ch, o.mfe_pct, o.mae_pct)
        o.status = status
        o.verdict = code
        o.verdict_tr = label

    def get_state(self) -> dict[str, Any]:
        history = self._read_history(limit=80)
        closed = [h for h in history if h.get("closed_at")]
        hits = sum(1 for h in closed if h.get("outcome", {}).get("status") == "hit")
        fakes = sum(1 for h in closed if h.get("outcome", {}).get("status") == "fake")
        weak = sum(1 for h in closed if h.get("outcome", {}).get("status") in ("weak", "mixed"))
        decided = hits + fakes + weak
        active = [_record_to_dict(r) for r in self._records.values()]
        active.sort(key=lambda x: -x["entered_at"])

        return {
            "active": active,
            "history": history,
            "stats": {
                "active_count": len(active),
                "closed_count": len(closed),
                "hit_count": hits,
                "fake_count": fakes,
                "weak_count": weak,
                "hit_rate_pct": round(hits / decided * 100, 1) if decided else None,
                "fake_rate_pct": round(fakes / decided * 100, 1) if decided else None,
                "pending_count": len(active),
            },
            "rules": {
                "hit_1d": f"MFE veya kapanış ≥ +{HIT_1D_PCT}% (24s)",
                "fake_1d": f"MAE veya kapanış ≤ {FAKE_1D_PCT}% (24s)",
                "hit_3d": f"≥ +{HIT_3D_PCT}% (72s)",
                "fake_3d": f"≤ {FAKE_3D_PCT}% (72s)",
                "note": "Liste dışına çıksa da 3 gün fiyat takibi sürer.",
            },
        }

    def _read_history(self, limit: int = 80) -> list[dict[str, Any]]:
        if not JOURNAL_FILE.exists():
            return []
        lines = JOURNAL_FILE.read_text(encoding="utf-8").splitlines()
        out: list[dict[str, Any]] = []
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
            if len(out) >= limit:
                break
        return out


def _record_to_dict(rec: SignalRecord) -> dict[str, Any]:
    d = asdict(rec)
    return d


def _record_from_dict(raw: dict[str, Any]) -> SignalRecord:
    oc = raw.get("outcome") or {}
    outcome = SignalOutcome(
        status=oc.get("status", "pending"),
        change_now_pct=float(oc.get("change_now_pct", 0)),
        mfe_pct=float(oc.get("mfe_pct", 0)),
        mae_pct=float(oc.get("mae_pct", 0)),
        change_1d_pct=oc.get("change_1d_pct"),
        change_3d_pct=oc.get("change_3d_pct"),
        verdict=oc.get("verdict", ""),
        verdict_tr=oc.get("verdict_tr", ""),
    )
    return SignalRecord(
        id=raw["id"],
        symbol=raw["symbol"],
        base=raw.get("base", ""),
        entered_at=float(raw["entered_at"]),
        entry_price=float(raw["entry_price"]),
        lead_score=int(raw.get("lead_score", 0)),
        confidence=raw.get("confidence", ""),
        potential_1d=raw.get("potential_1d", ""),
        potential_3d=raw.get("potential_3d", ""),
        leading_signals=list(raw.get("leading_signals", [])),
        kivanc_signals=list(raw.get("kivanc_signals", [])),
        rsi=float(raw.get("rsi", 0)),
        left_list_at=raw.get("left_list_at"),
        last_seen_at=float(raw.get("last_seen_at", raw["entered_at"])),
        closed_at=raw.get("closed_at"),
        outcome=outcome,
    )


signal_tracker = SignalTracker()
