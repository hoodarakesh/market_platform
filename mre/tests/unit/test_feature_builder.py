"""M3 acceptance: DefaultFeatureBuilder returns a frozen store with `_meta.*`
provenance; determinism and leakage hold end-to-end through the real
SQLite-backed repository."""

from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path

import pytest

from mre.feature_builder import DefaultFeatureBuilder
from mre.repository import SqliteHistoricalRepository
from tests.fixtures.repository_db import IST, NIFTY, VIX, build_fixture_db

SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)


@pytest.fixture
def builder() -> DefaultFeatureBuilder:
    return DefaultFeatureBuilder(session_open=SESSION_OPEN, session_close=SESSION_CLOSE)


def test_build_returns_frozen_store_with_expected_namespaces(builder, repo) -> None:
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    store = builder.build(NIFTY, as_of, repo)

    for ns in ("daily", "hourly", "tf15", "tf5", "external", "option_chain", "_meta"):
        assert store.is_frozen(ns), ns

    assert store.exists("hourly.close")
    assert store.exists("hourly.ema9")
    assert store.exists("hourly.ema20")
    assert store.exists("hourly.ema50")
    assert store.exists("hourly.adx")
    assert store.exists("hourly.adx_slope")
    assert store.exists("hourly.atr")
    assert store.exists("hourly.rsi")
    assert store.exists("tf15.vwap")
    assert store.exists("tf15.vwap_cross_count")
    assert store.exists("tf5.range_pct")
    assert store.exists("tf5.range_pct_avg")
    assert store.exists("daily.close")


def test_build_writes_meta_provenance_for_every_indicator_key(builder, repo) -> None:
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    store = builder.build(NIFTY, as_of, repo)

    meta = store.group("_meta")
    for expected_key in (
        "hourly.ema9",
        "hourly.adx",
        "hourly.adx_slope",
        "hourly.atr",
        "hourly.rsi",
        "tf15.vwap",
        "tf15.vwap_cross_count",
        "tf5.range_pct",
        "tf5.range_pct_avg",
        "daily.close",
    ):
        assert expected_key in meta, expected_key
        entry = meta[expected_key]
        assert entry["function"]
        assert isinstance(entry["inputs"], list)

    # Feature-on-feature provenance: adx_slope depends on adx, not on raw OHLC.
    assert meta["hourly.adx_slope"]["inputs"] == ["hourly.adx"]
    assert meta["tf15.vwap_cross_count"]["inputs"] == ["tf15.close", "tf15.vwap"]
    assert meta["tf5.range_pct_avg"]["inputs"] == ["tf5.range_pct"]
    # Raw OHLC provenance has no upstream store-key inputs.
    assert meta["daily.close"]["inputs"] == []


def test_build_is_deterministic(builder, repo) -> None:
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    store_a = builder.build(NIFTY, as_of, repo)
    store_b = builder.build(NIFTY, as_of, repo)
    assert store_a.export_json() == store_b.export_json()


def test_daily_bar_excluded_before_session_close(builder, repo) -> None:
    """CLAUDE.md: today's daily bar is not in `daily.*` until session close."""
    mid_session = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    after_close = datetime(2026, 1, 8, 15, 30, tzinfo=IST)

    store_mid = builder.build(NIFTY, mid_session, repo)
    store_after = builder.build(NIFTY, after_close, repo)

    daily_mid = store_mid.get_series("daily.close", 10)
    daily_after = store_after.get_series("daily.close", 10)

    assert daily_mid.index[-1].date() < date(2026, 1, 8)
    assert daily_after.index[-1].date() == date(2026, 1, 8)


def test_external_instrument_writes_vix(builder, repo) -> None:
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    store = builder.build(NIFTY, as_of, repo, external_instrument=VIX)
    assert store.exists("external.vix")
    assert store.get("external.vix") is not None


def test_no_external_instrument_leaves_external_empty(builder, repo) -> None:
    as_of = datetime(2026, 1, 8, 11, 0, tzinfo=IST)
    store = builder.build(NIFTY, as_of, repo)
    assert store.keys()  # sanity: store isn't empty overall
    external_keys = [k for k in store.keys() if k.startswith("external.")]  # noqa: SIM118 - store method, not dict
    assert external_keys == []


# ---------------------------------------------------------------------------
# Leakage: a T+1 minute row injected into the DB must not move the builder's
# output for as_of=T.
# ---------------------------------------------------------------------------


def test_builder_output_immune_to_future_leakage(builder, tmp_path: Path) -> None:
    import sqlite3

    clean_db = tmp_path / "clean.db"
    leaky_db = tmp_path / "leaky.db"
    # Both DBs cover only through 2026-01-06 — 2026-01-07 doesn't exist in
    # either yet, so the leaky DB's injected row below is a genuine "row
    # that shouldn't be there," not a duplicate of already-seeded data.
    session_dates = [date(2026, 1, 5), date(2026, 1, 6)]
    build_fixture_db(clean_db, session_dates=session_dates)
    build_fixture_db(leaky_db, session_dates=session_dates)

    as_of = datetime(2026, 1, 6, 15, 30, tzinfo=IST)
    future_ts = datetime(2026, 1, 7, 9, 15, tzinfo=IST)

    conn = sqlite3.connect(leaky_db)
    try:
        conn.execute(
            "INSERT INTO index_candles "
            "(symbol, instrument_key, timestamp, open, high, low, close, volume, open_interest) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (NIFTY, None, future_ts.isoformat(), 1.0, 1.0, 1.0, 1.0, 0, 0),
        )
        conn.commit()
    finally:
        conn.close()

    clean_repo = SqliteHistoricalRepository(clean_db)
    leaky_repo = SqliteHistoricalRepository(leaky_db)
    try:
        clean_store = builder.build(NIFTY, as_of, clean_repo)
        leaky_store = builder.build(NIFTY, as_of, leaky_repo)
    finally:
        clean_repo.close()
        leaky_repo.close()

    assert clean_store.export_json() == leaky_store.export_json()
