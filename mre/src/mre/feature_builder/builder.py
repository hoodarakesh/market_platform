"""``DefaultFeatureBuilder`` — §6.

Reads 1-minute candles (and the repository's own DAILY bars) through the
duck-typed ``CandleSource`` seam, resamples into the timeframes MIE expects,
computes indicators, and returns a frozen ``MarketFeatureStore`` with a
``_meta.*`` provenance namespace alongside the price namespaces.

Indicator periods (9/20/50 for EMA, 14 for ADX/ATR/RSI) are part of each raw
key's identity — ``hourly.ema20`` *is* period 20 — so they're literal
constants here, not YAML-configurable business thresholds.
"""

from __future__ import annotations

from datetime import datetime, time

import pandas as pd
from mie.feature_store import InMemoryFeatureStore, NamespaceOwner

from .alignment import (
    HOURLY_MINUTES,
    TF5_MINUTES,
    TF15_MINUTES,
    candles_to_frame,
    daily_effective_as_of,
    resample_ohlcv,
)
from .indicators import (
    adx,
    atr,
    ema,
    range_pct,
    range_pct_avg,
    rsi,
    vwap,
    vwap_cross_count,
)
from .metadata import ProvenanceRegistry
from .protocol import CandleSource

_EMA_PERIODS = (9, 20, 50)
_ADX_PERIOD = 14
_ATR_PERIOD = 14
_RSI_PERIOD = 14
_VWAP_CROSS_WINDOW = 20
_RANGE_AVG_WINDOW = 20

# 20 trading days of 1-minute bars comfortably covers the longest derived
# lookback MIE validates against (hourly >= 60 bars ~ 10 trading days).
_BARS_PER_SESSION = 375
_MINUTE_LOOKBACK_BARS = 20 * _BARS_PER_SESSION

# MIE's default short_series_daily threshold is 210; fetch with margin.
_DAILY_LOOKBACK_BARS = 260

_RAW_OHLC_COLUMNS = ("open", "high", "low", "close", "volume", "open_interest")
_BUILDER_VERSION = "1.0"


class DefaultFeatureBuilder:
    """Builds the frozen store MIE consumes, from a 1-minute candle source."""

    def __init__(self, session_open: time, session_close: time) -> None:
        self._session_open = session_open
        self._session_close = session_close

    def build(
        self,
        instrument: str,
        as_of: datetime,
        source: CandleSource,
        external_instrument: str | None = None,
    ) -> InMemoryFeatureStore:
        provenance = ProvenanceRegistry()
        store = InMemoryFeatureStore()

        minute_frame = candles_to_frame(
            source.get_candles(
                instrument, "MINUTE_1", as_of=as_of, lookback=_MINUTE_LOOKBACK_BARS
            )
        )
        daily_as_of = daily_effective_as_of(as_of, self._session_close)
        daily_frame = candles_to_frame(
            source.get_candles(
                instrument, "DAILY", as_of=daily_as_of, lookback=_DAILY_LOOKBACK_BARS
            )
        )

        with store.as_writer(NamespaceOwner.FEATURE_BUILDER):
            self._write_raw_ohlc(store, provenance, "daily", daily_frame)

            hourly_frame = resample_ohlcv(minute_frame, HOURLY_MINUTES, self._session_open)
            self._write_raw_ohlc(store, provenance, "hourly", hourly_frame)
            self._write_hourly_indicators(store, provenance, hourly_frame)

            tf15_frame = resample_ohlcv(minute_frame, TF15_MINUTES, self._session_open)
            self._write_raw_ohlc(store, provenance, "tf15", tf15_frame)
            self._write_tf15_indicators(store, provenance, tf15_frame)

            tf5_frame = resample_ohlcv(minute_frame, TF5_MINUTES, self._session_open)
            self._write_raw_ohlc(store, provenance, "tf5", tf5_frame)
            self._write_tf5_indicators(store, provenance, tf5_frame)

            if external_instrument is not None:
                self._write_external(store, provenance, source, external_instrument, as_of)

            store.set_many(provenance.as_meta_dict())

        for ns in ("daily", "hourly", "tf15", "tf5", "external", "option_chain", "_meta"):
            store.freeze(ns)

        return store

    # ------------------------------------------------------------------
    # Writers
    # ------------------------------------------------------------------

    def _write_raw_ohlc(
        self,
        store: InMemoryFeatureStore,
        provenance: ProvenanceRegistry,
        namespace: str,
        frame: pd.DataFrame,
    ) -> None:
        for column in _RAW_OHLC_COLUMNS:
            if column not in frame.columns:
                continue
            key = f"{namespace}.{column}"
            store.set(key, frame[column])
            provenance.record(
                key,
                inputs=[],
                function="repository.raw_candle",
                version=_BUILDER_VERSION,
            )

    def _write_hourly_indicators(
        self,
        store: InMemoryFeatureStore,
        provenance: ProvenanceRegistry,
        frame: pd.DataFrame,
    ) -> None:
        close = frame["close"] if "close" in frame else pd.Series(dtype=float)
        high = frame["high"] if "high" in frame else pd.Series(dtype=float)
        low = frame["low"] if "low" in frame else pd.Series(dtype=float)

        for period in _EMA_PERIODS:
            key = f"hourly.ema{period}"
            store.set(key, ema(close, period))
            provenance.record(
                key,
                inputs=["hourly.close"],
                function=f"ema(period={period})",
                version=_BUILDER_VERSION,
            )

        adx_series, adx_slope = adx(high, low, close, _ADX_PERIOD)
        store.set("hourly.adx", adx_series)
        provenance.record(
            "hourly.adx",
            inputs=["hourly.high", "hourly.low", "hourly.close"],
            function=f"adx(period={_ADX_PERIOD})",
            version=_BUILDER_VERSION,
        )
        store.set("hourly.adx_slope", adx_slope)
        provenance.record(
            "hourly.adx_slope",
            inputs=["hourly.adx"],
            function="adx_slope",
            version=_BUILDER_VERSION,
        )

        store.set("hourly.atr", atr(high, low, close, _ATR_PERIOD))
        provenance.record(
            "hourly.atr",
            inputs=["hourly.high", "hourly.low", "hourly.close"],
            function=f"atr(period={_ATR_PERIOD})",
            version=_BUILDER_VERSION,
        )

        store.set("hourly.rsi", rsi(close, _RSI_PERIOD))
        provenance.record(
            "hourly.rsi",
            inputs=["hourly.close"],
            function=f"rsi(period={_RSI_PERIOD})",
            version=_BUILDER_VERSION,
        )

    def _write_tf15_indicators(
        self,
        store: InMemoryFeatureStore,
        provenance: ProvenanceRegistry,
        frame: pd.DataFrame,
    ) -> None:
        if frame.empty:
            store.set("tf15.vwap", pd.Series(dtype=float))
            store.set("tf15.vwap_cross_count", pd.Series(dtype=float))
        else:
            session_date = pd.Series(frame.index.date, index=frame.index)
            vwap_series = vwap(
                frame["high"], frame["low"], frame["close"], frame["volume"], session_date
            )
            store.set("tf15.vwap", vwap_series)
            store.set(
                "tf15.vwap_cross_count",
                vwap_cross_count(frame["close"], vwap_series, _VWAP_CROSS_WINDOW),
            )

        provenance.record(
            "tf15.vwap",
            inputs=["tf15.high", "tf15.low", "tf15.close", "tf15.volume"],
            function="vwap",
            version=_BUILDER_VERSION,
        )
        provenance.record(
            "tf15.vwap_cross_count",
            inputs=["tf15.close", "tf15.vwap"],
            function=f"vwap_cross_count(window={_VWAP_CROSS_WINDOW})",
            version=_BUILDER_VERSION,
        )

    def _write_tf5_indicators(
        self,
        store: InMemoryFeatureStore,
        provenance: ProvenanceRegistry,
        frame: pd.DataFrame,
    ) -> None:
        if frame.empty:
            range_series = pd.Series(dtype=float)
        else:
            range_series = range_pct(frame["high"], frame["low"])
        store.set("tf5.range_pct", range_series)
        provenance.record(
            "tf5.range_pct",
            inputs=["tf5.high", "tf5.low"],
            function="range_pct",
            version=_BUILDER_VERSION,
        )

        store.set("tf5.range_pct_avg", range_pct_avg(range_series, _RANGE_AVG_WINDOW))
        provenance.record(
            "tf5.range_pct_avg",
            inputs=["tf5.range_pct"],
            function=f"range_pct_avg(window={_RANGE_AVG_WINDOW})",
            version=_BUILDER_VERSION,
        )

    def _write_external(
        self,
        store: InMemoryFeatureStore,
        provenance: ProvenanceRegistry,
        source: CandleSource,
        external_instrument: str,
        as_of: datetime,
    ) -> None:
        recent = source.get_candles(
            external_instrument, "MINUTE_1", as_of=as_of, lookback=1
        )
        if recent:
            store.set("external.vix", float(recent[-1].close))
        provenance.record(
            "external.vix",
            inputs=[],
            function="repository.external_close",
            version=_BUILDER_VERSION,
        )


__all__ = ["DefaultFeatureBuilder"]
