"""Predefined anomaly scenarios for demos and testing."""

from dataclasses import dataclass, field
from typing import Any

from building_sensors.core.types import AnomalyType, BuildingSystem


@dataclass(frozen=True)
class AnomalyScenario:
    """Predefined anomaly scenario for demo purposes."""

    name: str
    description: str
    system: BuildingSystem
    anomaly_type: AnomalyType
    sensor_pattern: str  # Glob pattern to match sensor IDs
    config: dict[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = field(default_factory=tuple)


# Predefined scenarios organized by building system
SCENARIOS: dict[str, AnomalyScenario] = {}


def _register(*scenarios: AnomalyScenario) -> None:
    """Register scenarios in the global dictionary."""
    for scenario in scenarios:
        SCENARIOS[scenario.name] = scenario


# HVAC Scenarios
_register(
    AnomalyScenario(
        name="hvac_temp_drift",
        description="Temperature sensor drifting upward - possible calibration issue or AHU malfunction",
        system=BuildingSystem.HVAC,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="hvac_temp_*",
        config={"drift_rate": 0.02, "direction": "up", "duration_seconds": 3600},
        tags=("temperature", "calibration", "hvac"),
    ),
    AnomalyScenario(
        name="hvac_humidity_spike",
        description="Sudden humidity spike - possible steam leak or HVAC failure",
        system=BuildingSystem.HVAC,
        anomaly_type=AnomalyType.SPIKE,
        sensor_pattern="hvac_humidity_*",
        config={"spike_multiplier": 1.8, "duration_seconds": 300},
        tags=("humidity", "spike", "hvac"),
    ),
    AnomalyScenario(
        name="hvac_co2_buildup",
        description="CO2 levels rising - ventilation failure or overcrowding",
        system=BuildingSystem.HVAC,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="hvac_co2_*",
        config={"drift_rate": 0.05, "direction": "up", "max_drift": 0.8},
        tags=("co2", "ventilation", "hvac"),
    ),
    AnomalyScenario(
        name="hvac_pressure_oscillation",
        description="Duct pressure oscillating - control system instability",
        system=BuildingSystem.HVAC,
        anomaly_type=AnomalyType.OSCILLATION,
        sensor_pattern="hvac_pressure_*",
        config={"frequency": 0.05, "amplitude": 0.15, "duration_seconds": 1800},
        tags=("pressure", "oscillation", "hvac"),
    ),
)

# Plumbing Scenarios
_register(
    AnomalyScenario(
        name="plumbing_leak_simulation",
        description="Gradual flow increase - developing pipe leak",
        system=BuildingSystem.PLUMBING,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="plumbing_flow_*",
        config={"drift_rate": 0.01, "direction": "up", "duration_seconds": 7200},
        tags=("leak", "flow", "plumbing"),
    ),
    AnomalyScenario(
        name="plumbing_pressure_drop",
        description="Water pressure dropping - pipe break or pump failure",
        system=BuildingSystem.PLUMBING,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="plumbing_pressure_*",
        config={"drift_rate": 0.03, "direction": "down", "max_drift": 0.4},
        tags=("pressure", "drop", "plumbing"),
    ),
    AnomalyScenario(
        name="plumbing_leak_detector_trigger",
        description="Leak detector triggered - water detected",
        system=BuildingSystem.PLUMBING,
        anomaly_type=AnomalyType.SPIKE,
        sensor_pattern="plumbing_leak_*",
        config={"spike_multiplier": 10.0, "duration_seconds": 600},
        tags=("leak", "detector", "plumbing"),
    ),
)

# Electrical Scenarios
_register(
    AnomalyScenario(
        name="electrical_voltage_sag",
        description="Voltage sagging - power quality issue or overload",
        system=BuildingSystem.ELECTRICAL,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="electrical_voltage_*",
        config={"drift_rate": 0.005, "direction": "down", "max_drift": 0.15},
        tags=("voltage", "sag", "electrical"),
    ),
    AnomalyScenario(
        name="electrical_thd_spike",
        description="Total harmonic distortion spike - non-linear load issue",
        system=BuildingSystem.ELECTRICAL,
        anomaly_type=AnomalyType.SPIKE,
        sensor_pattern="electrical_thd_*",
        config={"spike_multiplier": 3.0, "duration_seconds": 600},
        tags=("thd", "harmonics", "electrical"),
    ),
    AnomalyScenario(
        name="electrical_power_surge",
        description="Power consumption surge - unexpected load",
        system=BuildingSystem.ELECTRICAL,
        anomaly_type=AnomalyType.SPIKE,
        sensor_pattern="electrical_power_*",
        config={"spike_multiplier": 2.0, "duration_seconds": 120},
        tags=("power", "surge", "electrical"),
    ),
    AnomalyScenario(
        name="electrical_meter_stuck",
        description="Power meter stuck - sensor failure",
        system=BuildingSystem.ELECTRICAL,
        anomaly_type=AnomalyType.STUCK,
        sensor_pattern="electrical_power_*",
        config={"duration_seconds": 3600},
        tags=("stuck", "meter", "electrical"),
    ),
)

# Fire Safety Scenarios
_register(
    AnomalyScenario(
        name="fire_smoke_detector_alarm",
        description="Smoke detector triggered - possible fire or false alarm",
        system=BuildingSystem.FIRE_SAFETY,
        anomaly_type=AnomalyType.SPIKE,
        sensor_pattern="fire_smoke_*",
        config={"spike_multiplier": 100.0, "duration_seconds": 180},
        tags=("smoke", "alarm", "fire"),
    ),
    AnomalyScenario(
        name="fire_heat_detector_rise",
        description="Heat detector showing rising temperature",
        system=BuildingSystem.FIRE_SAFETY,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="fire_heat_*",
        config={"drift_rate": 0.1, "direction": "up", "duration_seconds": 300},
        tags=("heat", "fire", "temperature"),
    ),
)

# Elevator Scenarios
_register(
    AnomalyScenario(
        name="elevator_door_stuck",
        description="Elevator door stuck open",
        system=BuildingSystem.ELEVATORS,
        anomaly_type=AnomalyType.STUCK,
        sensor_pattern="elevator_door_*",
        config={"stuck_value": 1.0, "duration_seconds": 120},
        tags=("door", "stuck", "elevator"),
    ),
    AnomalyScenario(
        name="elevator_overload",
        description="Elevator load sensor showing overweight",
        system=BuildingSystem.ELEVATORS,
        anomaly_type=AnomalyType.OFFSET,
        sensor_pattern="elevator_load_*",
        config={"offset_percent": 30, "duration_seconds": 60},
        tags=("load", "overweight", "elevator"),
    ),
    AnomalyScenario(
        name="elevator_position_drift",
        description="Elevator position sensor drifting - encoder issue",
        system=BuildingSystem.ELEVATORS,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="elevator_position_*",
        config={"drift_rate": 0.02, "direction": "up"},
        tags=("position", "encoder", "elevator"),
    ),
)

# Environmental Scenarios
_register(
    AnomalyScenario(
        name="env_air_quality_degradation",
        description="Air quality degrading - VOC or PM2.5 rising",
        system=BuildingSystem.ENVIRONMENTAL,
        anomaly_type=AnomalyType.DRIFT,
        sensor_pattern="env_airquality_*",
        config={"drift_rate": 0.03, "direction": "up", "duration_seconds": 3600},
        tags=("air_quality", "voc", "environmental"),
    ),
    AnomalyScenario(
        name="env_vibration_anomaly",
        description="Unusual vibration detected - equipment issue",
        system=BuildingSystem.ENVIRONMENTAL,
        anomaly_type=AnomalyType.OSCILLATION,
        sensor_pattern="env_vibration_*",
        config={"frequency": 0.5, "amplitude": 0.3, "duration_seconds": 1200},
        tags=("vibration", "equipment", "environmental"),
    ),
    AnomalyScenario(
        name="env_flood_detection",
        description="Flood detector triggered - water intrusion",
        system=BuildingSystem.ENVIRONMENTAL,
        anomaly_type=AnomalyType.SPIKE,
        sensor_pattern="env_flood_*",
        config={"spike_multiplier": 100.0, "duration_seconds": 600},
        tags=("flood", "water", "environmental"),
    ),
)

# Lighting Scenarios
_register(
    AnomalyScenario(
        name="lighting_occupancy_stuck",
        description="Occupancy sensor stuck - motion detector failure",
        system=BuildingSystem.LIGHTING,
        anomaly_type=AnomalyType.STUCK,
        sensor_pattern="lighting_occupancy_*",
        config={"stuck_value": 1.0, "duration_seconds": 7200},
        tags=("occupancy", "stuck", "lighting"),
    ),
    AnomalyScenario(
        name="lighting_daylight_noisy",
        description="Daylight sensor showing noisy readings - sensor degradation",
        system=BuildingSystem.LIGHTING,
        anomaly_type=AnomalyType.NOISE_INCREASE,
        sensor_pattern="lighting_daylight_*",
        config={"noise_multiplier": 8.0, "duration_seconds": 3600},
        tags=("daylight", "noise", "lighting"),
    ),
)

# Security Scenarios
_register(
    AnomalyScenario(
        name="security_motion_false_positive",
        description="Motion detector triggering frequently - false positives",
        system=BuildingSystem.SECURITY,
        anomaly_type=AnomalyType.OSCILLATION,
        sensor_pattern="security_motion_*",
        config={"frequency": 0.02, "amplitude": 0.8, "duration_seconds": 1800},
        tags=("motion", "false_positive", "security"),
    ),
    AnomalyScenario(
        name="security_access_offline",
        description="Access control sensor offline - communication failure",
        system=BuildingSystem.SECURITY,
        anomaly_type=AnomalyType.DROPOUT,
        sensor_pattern="security_access_*",
        config={"dropout_behavior": "last_value", "duration_seconds": 600},
        tags=("access", "offline", "security"),
    ),
)

# Parking Scenarios
_register(
    AnomalyScenario(
        name="parking_occupancy_stuck",
        description="Parking occupancy sensor stuck - sensor failure",
        system=BuildingSystem.PARKING,
        anomaly_type=AnomalyType.STUCK,
        sensor_pattern="parking_occupancy_*",
        config={"duration_seconds": 3600},
        tags=("occupancy", "stuck", "parking"),
    ),
)


def list_scenarios(
    system: BuildingSystem | None = None,
    tags: list[str] | None = None,
) -> list[AnomalyScenario]:
    """List available scenarios with optional filtering.

    Args:
        system: Filter by building system.
        tags: Filter by tags (any match).

    Returns:
        List of matching scenarios.
    """
    scenarios = list(SCENARIOS.values())

    if system is not None:
        scenarios = [s for s in scenarios if s.system == system]

    if tags:
        tag_set = set(tags)
        scenarios = [s for s in scenarios if tag_set & set(s.tags)]

    return sorted(scenarios, key=lambda s: s.name)


def get_scenario(name: str) -> AnomalyScenario | None:
    """Get a scenario by name.

    Args:
        name: Scenario name.

    Returns:
        The scenario or None if not found.
    """
    return SCENARIOS.get(name)


def get_scenarios_for_system(system: BuildingSystem) -> list[AnomalyScenario]:
    """Get all scenarios for a building system.

    Args:
        system: Building system.

    Returns:
        List of scenarios for the system.
    """
    return list_scenarios(system=system)
