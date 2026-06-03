"""Tarayıcı web arayüzü — FastAPI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.scanner import MarketScanner

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
scanner = MarketScanner()
_bg_task: Optional[asyncio.Task] = None


class ConfigUpdate(BaseModel):
    interval_sec: Optional[int] = None
    top_n_by_volume: Optional[int] = None
    kline_interval: Optional[str] = None
    min_quote_volume_24h: Optional[float] = None
    min_leading_votes: Optional[int] = None
    min_buy_votes: Optional[int] = None
    volume_surge_ratio: Optional[float] = None
    min_rsi_entry: Optional[float] = None
    max_rsi_entry: Optional[float] = None
    max_mfi_entry: Optional[float] = None
    max_range_24h: Optional[float] = None
    max_change_24h: Optional[float] = None
    min_change_24h: Optional[float] = None
    kline_limit: Optional[int] = None
    require_rsi_erken: Optional[bool] = None
    only_buy_candidates: Optional[bool] = None
    min_kivanc_votes: Optional[int] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _bg_task
    _bg_task = asyncio.create_task(scanner.run_loop())
    yield
    scanner.stop()
    if _bg_task:
        _bg_task.cancel()
        try:
            await _bg_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Kripto Tarayıcı", lifespan=lifespan)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"message": "static/index.html eksik"}


@app.get("/api/state")
async def api_state():
    return await scanner.get_state()


@app.post("/api/config")
async def api_config(body: ConfigUpdate):
    scanner.update_config(body.model_dump(exclude_none=True))
    return {"ok": True, "config": (await scanner.get_state())["config"]}


@app.post("/api/scan-now")
async def api_scan_now():
    await scanner.scan_once()
    return await scanner.get_state()


@app.get("/api/tracking")
async def api_tracking():
    from src.signal_tracker import signal_tracker

    return signal_tracker.get_state()
