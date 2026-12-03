"""Provider manager — resolves the ACTIVE market data source.

Resolution order (MARKET_DATA_PROVIDER=auto):
  1. bybit  (product spec) — probe /v5/market/time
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

        # auto: prefer Bybit per spec
        bybit = BybitProvider()
        if await bybit.ping():
            self.provider = bybit
            self.symbol = settings.symbol
            self.selection_note = "bybit reachable — using bybit (spec default)"
            self.bybit_blocked = False
            return bybit

        await bybit.close()
        self.bybit_blocked = True
        okx = OkxProvider()
        if await okx.ping():
            self.provider = okx
            self.symbol = settings.fallback_symbol
            self.selection_note = (
                "bybit unreachable from this network — fell back to okx gold spot "
                "(XAUT-USDT, 1 token = 1 troy oz). Set MARKET_DATA_PROVIDER=bybit on an unrestricted server."
            )
            return okx
        await okx.close()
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
