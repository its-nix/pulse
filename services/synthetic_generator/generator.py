"""
Sensor Class Hierarchy
======================

This module defines the sensor simulation classes used by the synthetic generator.

Class Hierarchy:

    BaseSensor (ABC)
        Abstract base class defining the sensor interface:
        - generate_reading() -> Dict
        - trigger_anomaly(anomaly_type) -> None  
        - reset() -> None
        
    LinearRampSensor(BaseSensor)
        Base implementation for sensors that simulate anomalies as a linear ramp
        from normal_baseline to anomaly_target over ramp_up_duration seconds.
        Most concrete sensors inherit from this class.
        
    Concrete Sensor Classes (all inherit from LinearRampSensor):
        - Electrical: PowerMeterSensor, VoltageSensor, THDSensor
        - HVAC: HVACSensor, TemperatureSensor, HumiditySensor, CO2Sensor, 
                AirflowSensor, PressureSensor
        - Plumbing: LeakSensor
        - Fire Safety: SmokeDetectorSensor, HeatSensor, SprinklerSensor
        - Lighting: OccupancySensor, LightLevelSensor, EmergencyLightSensor
        - Security: MotionSensor, AccessControlSensor
        - Elevators: ElevatorPositionSensor, ElevatorDoorSensor, ElevatorLoadSensor
        - Environmental: AirQualitySensor, VibrationSensor, FloodSensor
        - Smart Rooms: SmartRoomSensor
        - Parking: ParkingOccupancySensor
        - Other: WasteBinSensor, IrrigationSensor, KitchenSensor

Usage:
    sensor = LeakSensor(sensor_id="LEAK_01", metadata={"floor": 1})
    reading = sensor.generate_reading()  # Normal reading
    sensor.trigger_anomaly()             # Start anomaly (gradual ramp)
    reading = sensor.generate_reading()  # Value ramping toward target
    sensor.reset()                       # Back to normal
"""

import random
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, Optional


class BaseSensor(ABC):
    def __init__(
        self, 
        sensor_id: str, 
        system: str, 
        metadata: Optional[Dict[str, Any]] = None
    ):
        self.sensor_id = sensor_id
        self.system = system
        self.metadata = metadata or {}

    @abstractmethod
    def generate_reading(self) -> Dict[str, Any]:
        """Generate a single sensor reading."""
        pass

    @abstractmethod
    def trigger_anomaly(self, anomaly_type: str = "default") -> None:
        """Trigger an anomaly state on the sensor."""
        pass

    @abstractmethod
    def reset(self) -> None:
        """Reset the sensor to normal state."""
        pass

    def _create_payload(self, value: float, unit: str) -> Dict[str, Any]:
        return {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "sensorId": self.sensor_id,
            "system": self.system,
            "value": round(value, 4),
            "unit": unit,
            "metadata": self.metadata
        }


class LinearRampSensor(BaseSensor):
    """
    A sensor that simulates a linear ramp anomaly.
    """
    def __init__(
        self, 
        sensor_id: str, 
        system: str,
        unit: str,
        normal_baseline: float,
        anomaly_target: float,
        metadata: Optional[Dict[str, Any]] = None,
        noise_std_dev: float = 0.1,
        ramp_up_duration: float = 60.0,
    ):
        super().__init__(sensor_id, system=system, metadata=metadata)
        self.unit = unit
        self.normal_baseline = normal_baseline
        self.anomaly_target = anomaly_target
        self.noise_std_dev = noise_std_dev
        self.ramp_up_duration = ramp_up_duration
        
        self.is_anomalous = False
        self.anomaly_start_time: Optional[float] = None

    def trigger_anomaly(self, anomaly_type: str = "default") -> None:
        if not self.is_anomalous:
            self.is_anomalous = True
            self.anomaly_start_time = time.time()

    def reset(self):
        self.is_anomalous = False
        self.anomaly_start_time = None

    def _get_current_baseline(self) -> float:
        if not self.is_anomalous or self.anomaly_start_time is None:
            return self.normal_baseline
        
        elapsed = time.time() - self.anomaly_start_time
        if elapsed >= self.ramp_up_duration:
            return self.anomaly_target
        
        # Linear interpolation
        progress = elapsed / self.ramp_up_duration
        return self.normal_baseline + (self.anomaly_target - self.normal_baseline) * progress

    def generate_reading(self) -> Dict[str, Any]:
        baseline = self._get_current_baseline()
        value = random.gauss(baseline, self.noise_std_dev)
        
        # Ensure value is not negative
        value = max(0.0, value)

        return self._create_payload(value, unit=self.unit)


class LeakSensor(LinearRampSensor):
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 0.5,
        leak_target: float = 3.0,
        noise_std_dev: float = 0.05,
        ramp_up_duration: float = 120.0,
        unit: str = "L/min"
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="plumbing",
            unit=unit,
            normal_baseline=normal_baseline,
            anomaly_target=leak_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )
    
    @property
    def is_leaking(self) -> bool:
        return self.is_anomalous
        
    @property
    def leak_start_time(self) -> Optional[float]:
        return self.anomaly_start_time
    
    @leak_start_time.setter
    def leak_start_time(self, value: Optional[float]):
        self.anomaly_start_time = value


class HVACSensor(LinearRampSensor):
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 10.0,
        overload_target: float = 15.0,
        noise_std_dev: float = 0.2,
        ramp_up_duration: float = 60.0,
        unit: str = "Amps"
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="hvac",
            unit=unit,
            normal_baseline=normal_baseline,
            anomaly_target=overload_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )

    @property
    def is_overloaded(self) -> bool:
        return self.is_anomalous
        
    @property
    def overload_start_time(self) -> Optional[float]:
        return self.anomaly_start_time
    
    @overload_start_time.setter
    def overload_start_time(self, value: Optional[float]):
        self.anomaly_start_time = value


# =============================================================================
# Electrical Sensors
# =============================================================================

class PowerMeterSensor(LinearRampSensor):
    """Power consumption sensor (kW)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 150.0,
        anomaly_target: float = 250.0,
        noise_std_dev: float = 5.0,
        ramp_up_duration: float = 60.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="electrical",
            unit="kW",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class VoltageSensor(LinearRampSensor):
    """Voltage sensor (V)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 230.0,
        anomaly_target: float = 195.0,  # Undervoltage
        noise_std_dev: float = 2.0,
        ramp_up_duration: float = 30.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="electrical",
            unit="V",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class THDSensor(LinearRampSensor):
    """Total Harmonic Distortion sensor (%)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 2.0,
        anomaly_target: float = 8.0,
        noise_std_dev: float = 0.3,
        ramp_up_duration: float = 90.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="electrical",
            unit="%",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# HVAC Sensors
# =============================================================================

class TemperatureSensor(LinearRampSensor):
    """Temperature sensor (°C)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 22.0,
        anomaly_target: float = 28.0,
        noise_std_dev: float = 0.3,
        ramp_up_duration: float = 120.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="hvac",
            unit="°C",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class HumiditySensor(LinearRampSensor):
    """Humidity sensor (% RH)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 45.0,
        anomaly_target: float = 75.0,
        noise_std_dev: float = 2.0,
        ramp_up_duration: float = 90.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="hvac",
            unit="% RH",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class CO2Sensor(LinearRampSensor):
    """CO2 sensor (ppm)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 420.0,
        anomaly_target: float = 1200.0,
        noise_std_dev: float = 20.0,
        ramp_up_duration: float = 60.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="hvac",
            unit="ppm",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class AirflowSensor(LinearRampSensor):
    """Airflow sensor (m³/h)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 500.0,
        anomaly_target: float = 150.0,  # Low airflow
        noise_std_dev: float = 20.0,
        ramp_up_duration: float = 45.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="hvac",
            unit="m³/h",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class PressureSensor(LinearRampSensor):
    """Pressure sensor (Pa)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 50.0,
        anomaly_target: float = 10.0,  # Low pressure
        noise_std_dev: float = 3.0,
        ramp_up_duration: float = 30.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="hvac",
            unit="Pa",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Fire Safety Sensors
# =============================================================================

class SmokeDetectorSensor(LinearRampSensor):
    """Smoke detector (% obs/m)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 0.1,
        anomaly_target: float = 5.0,
        noise_std_dev: float = 0.05,
        ramp_up_duration: float = 20.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="fire_safety",
            unit="% obs/m",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class HeatSensor(LinearRampSensor):
    """Heat sensor for fire detection (°C)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 25.0,
        anomaly_target: float = 60.0,
        noise_std_dev: float = 1.0,
        ramp_up_duration: float = 30.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="fire_safety",
            unit="°C",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class SprinklerSensor(LinearRampSensor):
    """Sprinkler system pressure sensor (bar)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 4.0,
        anomaly_target: float = 1.5,  # Low pressure
        noise_std_dev: float = 0.2,
        ramp_up_duration: float = 60.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="fire_safety",
            unit="bar",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Lighting Sensors
# =============================================================================

class OccupancySensor(LinearRampSensor):
    """Occupancy sensor (0-1 presence index)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 0.3,
        anomaly_target: float = 1.0,  # Constantly occupied / stuck
        noise_std_dev: float = 0.05,
        ramp_up_duration: float = 10.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="lighting",
            unit="presence",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class LightLevelSensor(LinearRampSensor):
    """Light level sensor (Lux)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 500.0,
        anomaly_target: float = 50.0,  # Lights failing
        noise_std_dev: float = 20.0,
        ramp_up_duration: float = 45.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="lighting",
            unit="Lux",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class EmergencyLightSensor(LinearRampSensor):
    """Emergency light battery level (%)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 100.0,
        anomaly_target: float = 20.0,  # Low battery
        noise_std_dev: float = 1.0,
        ramp_up_duration: float = 180.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="lighting",
            unit="%",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Security Sensors
# =============================================================================

class MotionSensor(LinearRampSensor):
    """Motion detection activity index."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 0.2,
        anomaly_target: float = 0.9,  # High unexpected activity
        noise_std_dev: float = 0.05,
        ramp_up_duration: float = 5.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="security",
            unit="activity",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class AccessControlSensor(LinearRampSensor):
    """Access attempts per minute."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 2.0,
        anomaly_target: float = 15.0,  # Brute force attempt
        noise_std_dev: float = 0.5,
        ramp_up_duration: float = 10.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="security",
            unit="attempts/min",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Elevator Sensors
# =============================================================================

class ElevatorPositionSensor(LinearRampSensor):
    """Elevator position (floor number)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 20.0,
        anomaly_target: float = 20.0,  # Stuck at same floor
        noise_std_dev: float = 0.0,  # No noise for stuck elevator
        ramp_up_duration: float = 1.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="elevators",
            unit="floor",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class ElevatorDoorSensor(LinearRampSensor):
    """Elevator door cycle count."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 50.0,
        anomaly_target: float = 200.0,  # Door malfunction - excessive cycles
        noise_std_dev: float = 5.0,
        ramp_up_duration: float = 30.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="elevators",
            unit="cycles/hr",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class ElevatorLoadSensor(LinearRampSensor):
    """Elevator load sensor (kg)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 300.0,
        anomaly_target: float = 1200.0,  # Overload
        noise_std_dev: float = 50.0,
        ramp_up_duration: float = 5.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="elevators",
            unit="kg",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Environmental Sensors
# =============================================================================

class AirQualitySensor(LinearRampSensor):
    """Air quality index (AQI)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 50.0,
        anomaly_target: float = 150.0,  # Unhealthy
        noise_std_dev: float = 5.0,
        ramp_up_duration: float = 60.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="environmental",
            unit="AQI",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class VibrationSensor(LinearRampSensor):
    """Vibration sensor (g)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 0.02,
        anomaly_target: float = 0.5,  # Mechanical fault
        noise_std_dev: float = 0.005,
        ramp_up_duration: float = 30.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="environmental",
            unit="g",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class FloodSensor(LinearRampSensor):
    """Flood detection water level (mm)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 0.0,
        anomaly_target: float = 50.0,  # Flooding
        noise_std_dev: float = 0.5,
        ramp_up_duration: float = 20.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="environmental",
            unit="mm",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Smart Room Sensors
# =============================================================================

class SmartRoomSensor(LinearRampSensor):
    """Multi-sensor for smart rooms (comfort index)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 80.0,
        anomaly_target: float = 40.0,  # Poor comfort
        noise_std_dev: float = 3.0,
        ramp_up_duration: float = 90.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="smart_rooms",
            unit="comfort",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Parking Sensors
# =============================================================================

class ParkingOccupancySensor(LinearRampSensor):
    """Parking occupancy (% full)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 60.0,
        anomaly_target: float = 100.0,  # Full
        noise_std_dev: float = 2.0,
        ramp_up_duration: float = 120.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="parking",
            unit="%",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


# =============================================================================
# Other Systems Sensors
# =============================================================================

class WasteBinSensor(LinearRampSensor):
    """Waste bin fill level (%)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 40.0,
        anomaly_target: float = 100.0,  # Overflow
        noise_std_dev: float = 3.0,
        ramp_up_duration: float = 180.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="waste_management",
            unit="%",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class IrrigationSensor(LinearRampSensor):
    """Irrigation soil moisture (%)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 60.0,
        anomaly_target: float = 20.0,  # Dry soil
        noise_std_dev: float = 3.0,
        ramp_up_duration: float = 240.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="irrigation",
            unit="%",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )


class KitchenSensor(LinearRampSensor):
    """Kitchen equipment temperature (°C)."""
    def __init__(
        self, 
        sensor_id: str, 
        metadata: Optional[Dict[str, Any]] = None,
        normal_baseline: float = 4.0,  # Fridge temp
        anomaly_target: float = 12.0,  # Fridge failing
        noise_std_dev: float = 0.5,
        ramp_up_duration: float = 60.0,
    ):
        super().__init__(
            sensor_id=sensor_id,
            system="kitchen",
            unit="°C",
            normal_baseline=normal_baseline,
            anomaly_target=anomaly_target,
            metadata=metadata,
            noise_std_dev=noise_std_dev,
            ramp_up_duration=ramp_up_duration
        )
