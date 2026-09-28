from datetime import UTC, datetime

from app.simulator.catalog import PARAMS
from app.simulator.signal import value_at

TS_NOON = datetime(2026, 7, 8, 10, 0, tzinfo=UTC)   # 12:00 Israel
TS_NIGHT = datetime(2026, 7, 8, 1, 0, tzinfo=UTC)   # 03:00 Israel


def test_catalog_covers_all_parameters():
    expected = {
        "vibration_rms", "supply_temp", "return_temp", "phase_load_l1", "phase_load_l2",
        "phase_load_l3", "thd", "panel_temp", "ups_impedance", "ups_battery_temp",
        "comms_temp", "comms_humidity", "flood", "energy_kw", "hvac_runtime",
        "lobby_temp", "lobby_humidity", "water_flow", "lighting_kw",
        # ingest-only main-panel current (ingestion spec §6.6)
        "panel_current_l1", "panel_current_l2", "panel_current_l3",
    }
    assert set(PARAMS) == expected


def test_deterministic_same_inputs_same_value():
    a = value_at(42, "vibration_rms", 2.2, TS_NOON, seed=1)
    b = value_at(42, "vibration_rms", 2.2, TS_NOON, seed=1)
    assert a == b


def test_seed_and_point_change_value():
    base = value_at(42, "vibration_rms", 2.2, TS_NOON, seed=1)
    assert value_at(42, "vibration_rms", 2.2, TS_NOON, seed=2) != base
    assert value_at(43, "vibration_rms", 2.2, TS_NOON, seed=1) != base


def test_daily_pattern_business_hours_higher():
    # average over many points to wash out noise
    noon = sum(value_at(i, "phase_load_l1", 55.0, TS_NOON, seed=1) for i in range(200)) / 200
    night = sum(value_at(i, "phase_load_l1", 55.0, TS_NIGHT, seed=1) for i in range(200)) / 200
    assert noon > night + 5


def test_healthy_values_stay_below_warning_thresholds():
    # PRD §9.2: vibration warning 4.5 mm/s; healthy signal must not cross it
    values = [
        value_at(i, "vibration_rms", 2.2, datetime(2026, 7, 8, h, 0, tzinfo=UTC), seed=1)
        for i in range(100) for h in range(24)
    ]
    assert max(values) < 4.5
    assert min(values) > 0
