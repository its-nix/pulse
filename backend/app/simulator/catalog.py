"""Parameter catalog: PRD §9.2-grounded baselines for the synthetic signal model.

Each entry describes a monitored parameter's healthy-state shape: a nominal
value, sensor noise, a business-hours ("daily") bump, and a weekend
("weekly") adjustment. `signal.value_at` combines these deterministically.
Values are chosen so a healthy signal stays clearly below the PRD §9.2
warning thresholds (see per-parameter comments for the relevant threshold).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ParamSpec:
    unit: str
    nominal: float
    noise_std: float
    daily_amp: float  # business-hours bump (09:00-17:00 Israel time)
    weekly_amp: float  # Fri/Sat (Israeli weekend) adjustment
    decimals: int


PARAMS: dict[str, ParamSpec] = {
    # Mechanical / HVAC
    "vibration_rms": ParamSpec("mm/s", 2.2, 0.15, 0.3, 0.0, 2),  # warning 4.5
    "supply_temp": ParamSpec("°C", 14.0, 0.3, 0.5, 0.0, 1),  # cooled supply air
    "return_temp": ParamSpec("°C", 24.0, 0.4, 1.0, 0.0, 1),
    "hvac_runtime": ParamSpec("fraction", 0.1, 0.02, 0.8, 0.0, 2),  # off-hours >1h flagged
    # Electrical panel
    "phase_load_l1": ParamSpec("%", 55.0, 2.0, 18.0, -8.0, 1),
    "phase_load_l2": ParamSpec("%", 55.0, 2.0, 18.0, -8.0, 1),
    "phase_load_l3": ParamSpec("%", 55.0, 2.0, 18.0, -8.0, 1),
    "thd": ParamSpec("%", 2.5, 0.2, 0.5, 0.0, 2),  # warning 5
    "panel_temp": ParamSpec("°C", 45.0, 1.5, 4.0, 0.0, 1),  # warning 60
    # Main-panel current per phase from a clamp-on CT (ingestion spec §6.6,
    # ADR 0003's first signal). Ingest-only today: no simulated topology uses
    # them; ingest derives `phase_load_lN` (%) from them via the panel's
    # `rated_current_a`, so the %-load rules fire unchanged.
    "panel_current_l1": ParamSpec("A", 60.0, 2.0, 20.0, -8.0, 1),
    "panel_current_l2": ParamSpec("A", 60.0, 2.0, 20.0, -8.0, 1),
    "panel_current_l3": ParamSpec("A", 60.0, 2.0, 20.0, -8.0, 1),
    # UPS / emergency power
    "ups_impedance": ParamSpec("mΩ", 8.0, 0.05, 0.0, 0.0, 2),  # drifts only under scenarios
    "ups_battery_temp": ParamSpec("°C", 28.0, 0.5, 1.0, 0.0, 1),  # warning 35
    # Comms room
    "comms_temp": ParamSpec("°C", 22.0, 0.4, 1.5, 0.0, 1),
    "comms_humidity": ParamSpec("%", 55.0, 1.5, 3.0, 0.0, 1),  # warning 65
    # Environment / water / lighting
    "flood": ParamSpec("bool", 0.0, 0.0, 0.0, 0.0, 0),  # constant 0 when healthy
    "lobby_temp": ParamSpec("°C", 23.0, 0.4, 1.5, 0.0, 1),
    "lobby_humidity": ParamSpec("%", 50.0, 2.0, 3.0, 0.0, 1),
    "water_flow": ParamSpec("m³/h", 1.2, 0.1, 0.3, 0.0, 2),
    # Energy
    "energy_kw": ParamSpec("kW", 40.0, 3.0, 30.0, -10.0, 1),  # scaled by branch size later
    "lighting_kw": ParamSpec("kW", 8.0, 0.5, 6.0, 0.0, 1),
}
