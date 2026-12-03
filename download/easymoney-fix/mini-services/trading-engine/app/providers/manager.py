"""Provider manager — resolves the ACTIVE market data source.

Single source of truth: **Bybit XAUUSDT** (product spec). The user trades the
Bybit perpetual — the engine must analyse the SAME market it displays. A spot
gold fallback (OKX XAUT-USDT) was removed deliberately: it carried a ~0.6%
basis vs the Bybit perp, so signals and prices diverged from the user's chart.

If Bybit is unreachable from the host (geo-block), the failure surfaces
loudly: the lifespan retry loop keeps probing every 60s and the UI shows the
stale status — no silent switching to a different instrument.
"""
from __future__ import annotations

import logging

from app.config import settings
from app.providers.base import MarketDataProvider
from app.providers.bybit import BybitProvider
from app.schemas import InstrumentSpec

log = logging.getLogger("emp.provider")


class ProviderManager:
    def __init__(self):
        self.provider: MarketDataProvider | None = None
        self.spec: InstrumentSpec | None = None
        self.symbol: str = settings.symbol
        self.selection_note: str = ""
        self.bybit_blocked: bool = False

    async def resolve(self) -> MarketDataProvider:
        choice = settings.market_data_provider.lower()
        if choice != "bybit":
            log.warning(
                "MARKET_DATA_PROVIDER=%s is no longer supported — using bybit (cross-exchange fallback removed)",
                choice,
            )
        provider = BybitProvider()
        ok = await provider.ping()  # probes the actual market-DATA endpoint (klines)
        self.provider = provider
        self.symbol = settings.symbol
        self.bybit_blocked = not ok
        if ok:
            self.selection_note = "bybit XAUUSDT (spec default)"
        else:
            self.selection_note = (
                "bybit unreachable from this network — data stays on XAUUSDT and will resume "
                "when bybit responds; retrying automatically (no fallback source by design)"
            )
            log.warning("bybit unreachable — continuing anyway (fail loud)")
        return provider

    async def verify_instrument(self) -> InstrumentSpec:
        if self.provider is None:
            raise RuntimeError("provider not resolved")
        self.spec = await self.provider.fetch_instrument(self.symbol)
        log.info(
            "instrument verified: %s %s status=%s tick=%s step=%s minQty=%s minNotional=%s",
            self.spec.provider,
            self.spec.symbol,
            self.spec.trading_status,
            self.spec.tick_size,
            self.spec.qty_step,
            self.spec.min_qty,
            self.spec.min_notional,
        )
        return self.spec


manager = ProviderManager()
