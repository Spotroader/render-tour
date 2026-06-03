"""Borsa bağlantısı: veri çekme ve emir (paper / live)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

import ccxt
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class Position:
    side: str  # "long" | "flat"
    entry_price: float = 0.0
    amount: float = 0.0
    opened_at: str = ""


@dataclass
class PaperState:
    balance_usdt: float = 10_000.0
    position: Position = field(default_factory=lambda: Position(side="flat"))


class ExchangeClient:
    def __init__(
        self,
        exchange_id: str,
        api_key: str,
        api_secret: str,
        symbol: str,
        timeframe: str,
        mode: str = "paper",
    ):
        self.symbol = symbol
        self.timeframe = timeframe
        self.mode = mode.lower()
        self.paper = PaperState()

        options = {"enableRateLimit": True}
        exchange_class = getattr(ccxt, exchange_id)
        if self.mode == "live" and api_key and api_secret:
            self.exchange = exchange_class(
                {"apiKey": api_key, "secret": api_secret, **options}
            )
        else:
            self.exchange = exchange_class(options)
            if self.mode == "live":
                logger.warning("API anahtarı yok — paper moduna düşülüyor")
                self.mode = "paper"

    def fetch_ohlcv(self, limit: int = 200) -> pd.DataFrame:
        raw = self.exchange.fetch_ohlcv(
            self.symbol, timeframe=self.timeframe, limit=limit
        )
        df = pd.DataFrame(
            raw, columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        return df

    def get_position(self) -> Position:
        if self.mode == "paper":
            return self.paper.position
        # Live: basit spot bakiye kontrolü
        base = self.symbol.split("/")[0]
        bal = self.exchange.fetch_balance()
        free_base = float(bal.get(base, {}).get("free", 0) or 0)
        if free_base > 0:
            ticker = self.exchange.fetch_ticker(self.symbol)
            return Position(
                side="long",
                amount=free_base,
                entry_price=float(ticker.get("last", 0)),
                opened_at="live",
            )
        return Position(side="flat")

    def market_buy(self, quote_amount: float) -> dict:
        if self.mode == "paper":
            ticker = self.exchange.fetch_ticker(self.symbol)
            price = float(ticker["last"])
            amount = quote_amount / price
            self.paper.balance_usdt -= quote_amount
            self.paper.position = Position(
                side="long",
                entry_price=price,
                amount=amount,
                opened_at=datetime.now(timezone.utc).isoformat(),
            )
            logger.info("[PAPER] ALIM %.6f @ %.2f", amount, price)
            return {"status": "paper_buy", "price": price, "amount": amount}

        return self.exchange.create_market_buy_order(
            self.symbol, None, params={"quoteOrderQty": quote_amount}
        )

    def market_sell_all(self) -> dict | None:
        pos = self.get_position()
        if pos.side != "long" or pos.amount <= 0:
            return None

        if self.mode == "paper":
            ticker = self.exchange.fetch_ticker(self.symbol)
            price = float(ticker["last"])
            proceeds = pos.amount * price
            self.paper.balance_usdt += proceeds
            self.paper.position = Position(side="flat")
            logger.info("[PAPER] SATIM %.6f @ %.2f", pos.amount, price)
            return {"status": "paper_sell", "price": price, "amount": pos.amount}

        return self.exchange.create_market_sell_order(self.symbol, pos.amount)
