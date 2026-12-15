"""Unit tests for the pure-Python PrepaidPowerEngine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
import types

import pytest


def _load_engine_module():
    """Load const.py and engine.py directly without importing Home Assistant."""
    pkg_dir = (
        Path(__file__).resolve().parent.parent
        / "custom_components"
        / "prepaid_power_tracker"
    )
    pkg_name = "prepaid_power_tracker_testpkg"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(pkg_dir)]
    sys.modules[pkg_name] = pkg

    const_spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.const", pkg_dir / "const.py"
    )
    const_mod = importlib.util.module_from_spec(const_spec)
    sys.modules[f"{pkg_name}.const"] = const_mod
    assert const_spec and const_spec.loader
    const_spec.loader.exec_module(const_mod)

    engine_spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.engine", pkg_dir / "engine.py"
    )
    engine_mod = importlib.util.module_from_spec(engine_spec)
    sys.modules[f"{pkg_name}.engine"] = engine_mod
    assert engine_spec and engine_spec.loader
    engine_spec.loader.exec_module(engine_mod)
    return const_mod, engine_mod


CONST, ENGINE = _load_engine_module()
PrepaidPowerEngine = ENGINE.PrepaidPowerEngine
H1 = CONST.HOUSEHOLD_1_ID
H2 = CONST.HOUSEHOLD_2_ID


def _dt(year=2026, month=12, day=2, hour=10, minute=0, second=0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def test_left_riemann_sum_integration_and_deduction() -> None:
    engine = PrepaidPowerEngine("Main House", "Cottage", 100.0, 100.0)
    t0 = _dt(hour=10, minute=0)
    t1 = t0 + timedelta(minutes=3)
    t2 = t1 + timedelta(minutes=3)

    # First sample seeds power (1000 W) without integrating prior unknown period
    assert engine.ingest_power(H1, 1000.0, t0) == pytest.approx(0.0)

    # 3 min (0.05 h) at 1000 W => 0.05 kWh, then power jumps to 2000 W
    delta1 = engine.ingest_power(H1, 2000.0, t1)
    assert delta1 == pytest.approx(0.05)

    # 3 min (0.05 h) at 2000 W => 0.10 kWh (Left Riemann Sum uses previous reading = 2000 W)
    delta2 = engine.ingest_power(H1, 0.0, t2)
    assert delta2 == pytest.approx(0.10)

    hh1 = engine.households[H1]
    assert hh1.total_kwh == pytest.approx(0.15)
    assert hh1.monthly_kwh == pytest.approx(0.15)
    assert hh1.remaining_units == pytest.approx(99.85)


def test_unavailable_sensor_pauses_integration() -> None:
    engine = PrepaidPowerEngine("Main House", "Cottage", 50.0, 50.0)
    t0 = _dt(hour=10)
    t1 = t0 + timedelta(minutes=3)
    t2 = t1 + timedelta(hours=2)

    engine.ingest_power(H1, 1000.0, t0)
    # Sensor goes unavailable at t1: integrates 3m of 1000 W = 0.05 kWh, then pauses
    assert engine.ingest_power(H1, None, t1) == pytest.approx(0.05)
    # Sensor returns 2h later: no phantom integration during outage
    assert engine.ingest_power(H1, 500.0, t2) == pytest.approx(0.0)
    assert engine.households[H1].total_kwh == pytest.approx(0.05)


def test_record_and_delete_purchase_updates_balances_and_next_to_pay() -> None:
    engine = PrepaidPowerEngine("Main House", "Cottage", 10.0, 10.0)
    now = _dt()

    assert engine.get_next_to_pay()["next_household_name"] == "Even"

    rec = engine.record_purchase(
        household_id=H1,
        units=200.0,
        now=now,
        cost=800.0,
        note="Voucher #123",
        submitted_by="Barend",
        user_id="user_abc",
    )
    assert rec.submitted_by == "Barend"
    assert engine.households[H1].remaining_units == pytest.approx(210.0)
    assert engine.households[H1].purchased_total_cost == pytest.approx(800.0)

    # Cottage (10 kWh) is closer to zero than Main House (210 kWh)
    nxt = engine.get_next_to_pay()
    assert nxt["next_household_id"] == H2
    assert nxt["next_household_name"] == "Cottage"
    assert nxt["difference_kwh"] == pytest.approx(200.0)

    # Undo purchase restores exact previous balance
    engine.delete_purchase(rec.id)
    assert engine.households[H1].remaining_units == pytest.approx(10.0)
    assert engine.households[H1].purchased_total_kwh == pytest.approx(0.0)
    assert engine.households[H1].purchased_total_cost == pytest.approx(0.0)
    assert engine.get_next_to_pay()["next_household_name"] == "Even"


def test_monthly_rollover_archives_history_and_resets_monthly() -> None:
    engine = PrepaidPowerEngine("Main House", "Cottage", 100.0, 100.0)
    dec_t0 = _dt(2026, 12, 31, 23, 54)
    dec_t1 = _dt(2026, 12, 31, 23, 57)
    jan_t0 = _dt(2027, 1, 1, 0, 0)

    engine.ingest_power(H1, 1500.0, dec_t0)
    engine.ingest_power(H1, 1500.0, dec_t1)  # 3 min at 1500 W = 0.075 kWh in Dec
    assert engine.households[H1].monthly_kwh == pytest.approx(0.075)

    # Entering Jan 2027 archives Dec 2026 and resets monthly_kwh before adding Jan usage
    engine.ingest_power(H1, 500.0, jan_t0)
    hh1 = engine.households[H1]
    assert hh1.current_month == "2027-01"
    assert hh1.monthly_history["2026-12"] == pytest.approx(0.075)
    assert hh1.monthly_kwh == pytest.approx(0.075)
    assert hh1.total_kwh == pytest.approx(0.15)


def test_calibrate_meter_proportional_and_equal() -> None:
    engine = PrepaidPowerEngine("Main House", "Cottage", 100.0, 100.0)
    t = _dt(hour=10)

    # Simulate 20 x 3-minute ticks (= 1 hour): H1 uses 3 kWh (75%), H2 uses 1 kWh (25%)
    engine.ingest_power(H1, 3000.0, t)
    engine.ingest_power(H2, 1000.0, t)
    for _ in range(20):
        t = t + timedelta(minutes=3)
        engine.ingest_power(H1, 3000.0, t)
        engine.ingest_power(H2, 1000.0, t)

    # Tracked combined = 97 + 99 = 196. Physical meter reads 192 (drift = -4 kWh)
    summary = engine.calibrate_meter(
        actual_meter_units=192.0,
        now=t,
        split_mode=CONST.SPLIT_MODE_PROPORTIONAL,
        submitted_by="Barend",
    )
    assert summary["drift_units"] == pytest.approx(-4.0)
    # 75% of -4 = -3 for H1; 25% of -4 = -1 for H2
    assert engine.households[H1].remaining_units == pytest.approx(94.0)
    assert engine.households[H2].remaining_units == pytest.approx(98.0)
    assert engine.combined_remaining_units == pytest.approx(192.0)

    # Equal split calibration to 190 (drift = -2 => -1 each)
    engine.calibrate_meter(190.0, t, split_mode=CONST.SPLIT_MODE_EQUAL)
    assert engine.households[H1].remaining_units == pytest.approx(93.0)
    assert engine.households[H2].remaining_units == pytest.approx(97.0)


def test_storage_round_trip_preserves_state_and_updated_names() -> None:
    engine = PrepaidPowerEngine("House A", "House B", 50.0, 40.0)
    engine.record_purchase(H2, 100.0, _dt(), cost=350.0, submitted_by="Barend")
    raw = engine.to_storage_dict()

    restored = PrepaidPowerEngine("Main House", "Flatlet")
    restored.load_storage_dict(raw)

    assert restored.households[H1].name == "Main House"
    assert restored.households[H2].name == "Flatlet"
    assert restored.households[H2].remaining_units == pytest.approx(140.0)
    assert len(restored.purchases) == 1
    assert restored.purchases[0].submitted_by == "Barend"


def test_estimate_days_remaining() -> None:
    engine = PrepaidPowerEngine("Main House", "Cottage", 100.0, 100.0)
    # 2 full days elapsed in Dec (Dec 3 at 00:00), 40 kWh used => 20 kWh/day => 8 days left on 160 kWh
    t0 = _dt(2026, 12, 1, 0, 0)
    t1 = _dt(2026, 12, 3, 0, 0)
    engine.households[H1].current_month = "2026-12"
    engine.households[H2].current_month = "2026-12"
    engine.households[H1].monthly_kwh = 30.0
    engine.households[H2].monthly_kwh = 10.0
    engine.households[H1].remaining_units = 70.0
    engine.households[H2].remaining_units = 90.0

    est = engine.estimate_days_remaining(t1)
    assert est == pytest.approx(8.0)


def test_pending_voucher_lifecycle_and_token_formatting() -> None:
    engine = PrepaidPowerEngine("Botes Household", "Hugo Household", 20.0, 5.0)
    t0 = _dt(hour=10)
    t1 = _dt(hour=10, minute=15)

    # Household 2 submits a pending voucher with a 20-digit token
    pending = engine.record_purchase(
        household_id=H2,
        units=250.0,
        now=t0,
        cost=950.0,
        token="1234-5678-9012-3456-7890",
        status=CONST.STATUS_PENDING,
        submitted_by="Hugo",
        user_id="uid_hugo",
    )
    assert pending.status == CONST.STATUS_PENDING
    assert pending.token == "1234 5678 9012 3456 7890"
    assert pending.loaded_by is None
    # Pending voucher must NOT credit balance yet
    assert engine.households[H2].remaining_units == pytest.approx(5.0)
    assert engine.households[H2].purchased_total_kwh == pytest.approx(0.0)
    assert len(engine.get_pending_vouchers()) == 1

    # Household 1 types token into physical meter and marks it loaded
    loaded = engine.mark_voucher_loaded(pending.id, now=t1, loaded_by="Barend")
    assert loaded.status == CONST.STATUS_LOADED
    assert loaded.loaded_by == "Barend"
    assert loaded.loaded_at == t1.isoformat(timespec="seconds")
    assert engine.households[H2].remaining_units == pytest.approx(255.0)
    assert engine.households[H2].purchased_total_kwh == pytest.approx(250.0)
    assert engine.households[H2].purchased_total_cost == pytest.approx(950.0)
    assert len(engine.get_pending_vouchers()) == 0
    assert engine.get_next_to_pay()["next_household_id"] == H1


def test_cancel_pending_voucher_does_not_alter_balance() -> None:
    engine = PrepaidPowerEngine("Botes Household", "Hugo Household", 20.0, 5.0)
    rec = engine.record_purchase(
        household_id=H2,
        units=100.0,
        now=_dt(),
        cost=400.0,
        token="11112222333344445555",
        status=CONST.STATUS_PENDING,
        submitted_by="Hugo",
    )
    assert engine.households[H2].remaining_units == pytest.approx(5.0)

    engine.delete_purchase(rec.id)
    assert engine.households[H2].remaining_units == pytest.approx(5.0)
    assert len(engine.purchases) == 0


def test_power_outage_reload_does_not_integrate_phantom_kwh() -> None:
    """Regression test: abruptly losing power while drawing load must not add phantom kWh on boot."""
    engine = PrepaidPowerEngine("Barend", "Chris", 10.0, 10.0)
    t_before = _dt(hour=10, minute=0)
    engine.ingest_power(H1, 1500.0, t_before)
    engine.households[H1].total_kwh = 1.2
    engine.households[H1].monthly_kwh = 1.2
    saved = engine.to_storage_dict()

    # Simulate power returning 90 minutes later and HA loading storage on boot
    restarted = PrepaidPowerEngine("Barend", "Chris")
    restarted.load_storage_dict(saved)
    t_after = t_before + timedelta(minutes=90)
    delta = restarted.ingest_power(H1, 500.0, t_after)

    assert delta == pytest.approx(0.0)
    assert restarted.households[H1].total_kwh == pytest.approx(1.2)
    assert restarted.households[H1].monthly_kwh == pytest.approx(1.2)
    assert restarted.households[H1].remaining_units == pytest.approx(10.0)


def test_large_gap_over_5_minutes_skips_integration() -> None:
    """Defense-in-depth: any gap > 5 minutes skips integration instead of inventing power usage."""
    engine = PrepaidPowerEngine("Barend", "Chris", 10.0, 10.0)
    t0 = _dt(hour=10, minute=0)
    t_gap = t0 + timedelta(minutes=10)

    engine.ingest_power(H1, 2000.0, t0)
    delta = engine.ingest_power(H1, 100.0, t_gap)
    assert delta == pytest.approx(0.0)
    assert engine.households[H1].total_kwh == pytest.approx(0.0)

