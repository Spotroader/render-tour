"""Ana trader bot döngüsü."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv

from src.exchange import ExchangeClient
from src.indicators import Signal, aggregate_signal, compute_votes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("trader_bot")


def load_indicator_config() -> dict:
    path = Path(__file__).resolve().parent.parent / "config" / "indicators.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_once(client: ExchangeClient, cfg: dict, quote_size: float) -> None:
    df = client.fetch_ohlcv(limit=250)
    votes = compute_votes(df, cfg)
    signal, triggered = aggregate_signal(
        votes,
        min_confirmations=int(cfg.get("min_confirmations", 2)),
        allow_short=bool(cfg.get("allow_short", False)),
    )

    pos = client.get_position()
    last_close = float(df["close"].iloc[-1])
    vote_summary = ", ".join(f"{v.name}={v.signal.value}" for v in votes)

    logger.info(
        "Fiyat=%.2f | Sinyal=%s | Pozisyon=%s | %s",
        last_close,
        signal.value,
        pos.side,
        vote_summary,
    )

    if signal == Signal.BUY and pos.side == "flat":
        logger.info("ALIM tetiklendi: %s", [t.detail for t in triggered])
        client.market_buy(quote_size)

    elif signal == Signal.SELL and pos.side == "long":
        logger.info("SATIM tetiklendi: %s", [t.detail for t in triggered])
        client.market_sell_all()


def main() -> None:
    load_dotenv()
    root = Path(__file__).resolve().parent.parent

    cfg = load_indicator_config()
    client = ExchangeClient(
        exchange_id=os.getenv("EXCHANGE_ID", "binance"),
        api_key=os.getenv("API_KEY", ""),
        api_secret=os.getenv("API_SECRET", ""),
        symbol=os.getenv("SYMBOL", "BTC/USDT"),
        timeframe=os.getenv("TIMEFRAME", "15m"),
        mode=os.getenv("TRADING_MODE", "paper"),
    )

    quote_size = float(os.getenv("QUOTE_SIZE_USDT", "50"))
    interval = int(os.getenv("POLL_INTERVAL_SEC", "60"))

    logger.info(
        "Bot başladı | %s %s | mod=%s | onay=%s",
        client.symbol,
        client.timeframe,
        client.mode,
        cfg.get("min_confirmations", 2),
    )

    while True:
        try:
            run_once(client, cfg, quote_size)
        except Exception:
            logger.exception("Döngü hatası")
        time.sleep(interval)


if __name__ == "__main__":
    main()
