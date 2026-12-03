"""Provider manager — resolves the ACTIVE market data source.

Resolution order (MARKET_DATA_PROVIDER=auto):
  1. bybit  (product spec) — probe the market-DATA endpoint (klines)
  2. okx    (real gold fallback for restricted networks, e.g. this sandbox)
When a provider is forced via env, it is used as-is and failures surface loudly.
The active provider + verified instrument specs are exposed to the UI so the
user always knows exactly which market is being analysed.
"""
from __future__ import annotations

import logging

from app.config import settings
from app.providers.base import MarketDataProvider
from app.providers.bybit import BybitProvider
from app.providers.okx import OkxProvider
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
        if choice in ("bybit", "okx"):
            provider = self._instantiate(choice)
            ok = await provider.ping()
            if not ok:
                log.warning("forced provider %s unreachable — continuing anyway (fail loud)", choice)
            self.provider = provider
            self.symbol = settings.symbol if choice == "bybit" else settings.fallback_symbol
            self.bybit_blocked = choice == "bybit" and not ok
            self.selection_note = f"forced by MARKET_DATA_PROVIDER={choice}"
            return provider

        # auto: prefer Bybit per spec — BUT only when it can actually STREAM.
        # REST-only reachability is not enough for a live price (this sandbox
        # allows bybit REST while blocking its ws handshake), so when bybit is
        # REST-ok but ws-dead and okx is fully capable (REST + ws), okx wins.
        bybit = BybitProvider()
        bybit_rest = await bybit.ping()
        bybit_ws = await bybit.ws_ok() if bybit_rest else False
        if bybit_rest and bybit_ws:
            self.provider = bybit
            self.symbol = settings.symbol
            self.selection_note = "bybit reachable — using bybit (spec default)"
            self.bybit_blocked = False
            return bybit

        okx = OkxProvider()
        okx_rest = await okx.ping()
        okx_ws = await okx.ws_ok() if okx_rest else False
        if bybit_rest and not (okx_rest and okx_ws):
            # bybit REST works and okx cannot fully stream either — stay on
            # bybit; the REST poll loop keeps the price fresh.
            self.provider = bybit
            self.symbol = settings.symbol
            self.selection_note = "bybit REST reachable (ws blocked) — REST poll cadence"
            self.bybit_blocked = False
            return bybit

        if okx_rest:
            await bybit.close()
            self.bybit_blocked = not bybit_rest
            self.provider = okx
            self.symbol = settings.fallback_symbol
            if bybit_rest and not bybit_ws:
                self.selection_note = (
                    "bybit REST reachable but its ws is blocked — streaming live via okx gold spot "
                    "(XAUT-USDT, 1 token = 1 troy oz, tracks XAUUSD closely)"
                )
            else:
                self.selection_note = (
                    "bybit unreachable from this network — fell back to okx gold spot "
                    "(XAUT-USDT, 1 token = 1 troy oz). Set MARKET_DATA_PROVIDER=bybit on an unrestricted server."
                )
            return okx
        await okx.close()
        if bybit_rest:
            await bybit.close()
        raise RuntimeError("no market data provider reachable (bybit and okx both failed)")

    def _instantiate(self, choice: str) -> MarketDataProvider:
        return BybitProvider() if choice == "bybit" else OkxProvider()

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
