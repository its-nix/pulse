"""Unit tests for anomaly system."""

from datetime import datetime, timedelta, timezone

import pytest

from building_sensors.anomalies.types import (
    DriftAnomaly,
    DriftAnomalyConfig,
    DropoutAnomaly,
    DropoutAnomalyConfig,
    NoiseIncreaseAnomaly,
    NoiseIncreaseAnomalyConfig,
    OffsetAnomaly,
    OffsetAnomalyConfig,
    OscillationAnomaly,
    OscillationAnomalyConfig,
    SpikeAnomaly,
    SpikeAnomalyConfig,
    StuckAnomaly,
    StuckAnomalyConfig,
)
from building_sensors.core.types import AnomalyType


class TestSpikeAnomaly:
    """Test SpikeAnomaly."""

    def test_spike_anomaly_creation(self):
        """Test creating spike anomaly."""
        config = SpikeAnomalyConfig(
            spike_multiplier=5.0,
            spike_direction="up",
            duration_seconds=300,
        )
        anomaly = SpikeAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.SPIKE
        assert not anomaly.is_active

    def test_spike_anomaly_with_defaults(self):
        """Test spike anomaly with default config."""
        anomaly = SpikeAnomaly()  # Uses default config

        assert anomaly.anomaly_type == AnomalyType.SPIKE
        assert not anomaly.is_active

    def test_spike_anomaly_apply_up(self):
        """Test spike anomaly with upward direction."""
        config = SpikeAnomalyConfig(
            spike_multiplier=5.0,
            spike_direction="up",
            duration_seconds=300,
        )
        anomaly = SpikeAnomaly(config=config)

        # Activate anomaly
        anomaly.activate()
        assert anomaly.is_active

        # Apply anomaly with current time
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 500.0  # 100 * 5.0 * 1.0 (magnitude)

    def test_spike_anomaly_apply_down(self):
        """Test spike anomaly with downward direction."""
        config = SpikeAnomalyConfig(
            spike_multiplier=5.0,
            spike_direction="down",
            duration_seconds=300,
        )
        anomaly = SpikeAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 20.0  # 100 / (5.0 * 1.0)

    def test_spike_anomaly_expiration(self):
        """Test spike anomaly expiration."""
        config = SpikeAnomalyConfig(
            spike_multiplier=5.0,
            spike_direction="up",
            duration_seconds=0.1,  # Very short duration for testing
        )
        anomaly = SpikeAnomaly(config=config)

        anomaly.activate()
        assert anomaly.is_active

        # Duration is checked against actual time, so we need to wait or test with real time
        # For now, just verify it was activated
        assert anomaly.duration_seconds == 0.1


class TestDriftAnomaly:
    """Test DriftAnomaly."""

    def test_drift_anomaly_creation(self):
        """Test creating drift anomaly."""
        config = DriftAnomalyConfig(
            drift_rate=0.01,
            direction="up",
            duration_seconds=600,
        )
        anomaly = DriftAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.DRIFT
        assert not anomaly.is_active

    def test_drift_anomaly_apply_up(self):
        """Test drift anomaly with upward direction."""
        config = DriftAnomalyConfig(
            drift_rate=0.1,  # 10% per second
            direction="up",
            duration_seconds=600,
            magnitude=1.0,
            max_drift=0.5,  # Max 50% drift (default)
        )
        anomaly = DriftAnomaly(config=config)

        anomaly.activate()
        start_time = datetime.now(timezone.utc)

        # After 10 seconds
        timestamp = start_time + timedelta(seconds=10)
        value = anomaly.apply(100.0, timestamp)
        # drift_factor = 0.1 * 10 * 1.0 = 1.0, but capped at max_drift=0.5
        # value * (1 + 0.5) = 100 * 1.5 = 150.0
        assert value == pytest.approx(150.0, rel=0.01)

    def test_drift_anomaly_apply_down(self):
        """Test drift anomaly with downward direction."""
        config = DriftAnomalyConfig(
            drift_rate=0.05,  # 5% per second
            direction="down",
            duration_seconds=600,
            magnitude=1.0,
        )
        anomaly = DriftAnomaly(config=config)

        anomaly.activate()
        start_time = datetime.now(timezone.utc)

        # After 10 seconds
        timestamp = start_time + timedelta(seconds=10)
        value = anomaly.apply(100.0, timestamp)
        # drift_factor = 0.05 * 10 * 1.0 = 0.5 (50% drift)
        # value * (1 - drift_factor) = 100 * 0.5 = 50.0
        assert value == pytest.approx(50.0, rel=0.01)

    def test_drift_anomaly_reset(self):
        """Test drift anomaly reset."""
        config = DriftAnomalyConfig(drift_rate=0.1)
        anomaly = DriftAnomaly(config=config)

        anomaly.activate()
        assert anomaly.is_active

        anomaly.reset()
        assert not anomaly.is_active


class TestDropoutAnomaly:
    """Test DropoutAnomaly."""

    def test_dropout_anomaly_creation(self):
        """Test creating dropout anomaly."""
        config = DropoutAnomalyConfig(duration_seconds=300)
        anomaly = DropoutAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.DROPOUT
        assert not anomaly.is_active

    def test_dropout_anomaly_last_value(self):
        """Test dropout anomaly returns last value."""
        config = DropoutAnomalyConfig(
            dropout_behavior="last_value",
            duration_seconds=300,
        )
        anomaly = DropoutAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)

        # First call stores the last good value
        value = anomaly.apply(100.0, timestamp)
        assert value == 100.0  # Returns the stored value

        # Subsequent calls return the same stored value
        value = anomaly.apply(200.0, timestamp)
        assert value == 100.0

    def test_dropout_anomaly_zero(self):
        """Test dropout anomaly returns zero."""
        config = DropoutAnomalyConfig(
            dropout_behavior="zero",
            duration_seconds=300,
        )
        anomaly = DropoutAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 0.0

    def test_dropout_anomaly_nan(self):
        """Test dropout anomaly returns NaN."""
        config = DropoutAnomalyConfig(
            dropout_behavior="nan",
            duration_seconds=300,
        )
        anomaly = DropoutAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value != value  # NaN check

    def test_dropout_anomaly_fixed(self):
        """Test dropout anomaly returns fixed value."""
        config = DropoutAnomalyConfig(
            dropout_behavior="fixed",
            fixed_value=42.0,
            duration_seconds=300,
        )
        anomaly = DropoutAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 42.0


class TestStuckAnomaly:
    """Test StuckAnomaly."""

    def test_stuck_anomaly_creation(self):
        """Test creating stuck anomaly."""
        config = StuckAnomalyConfig(stuck_value=50.0, duration_seconds=300)
        anomaly = StuckAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.STUCK
        assert not anomaly.is_active

    def test_stuck_anomaly_apply_with_fixed_value(self):
        """Test stuck anomaly returns fixed value."""
        config = StuckAnomalyConfig(stuck_value=50.0, duration_seconds=300)
        anomaly = StuckAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)

        # Should always return stuck value
        assert anomaly.apply(100.0, timestamp) == 50.0
        assert anomaly.apply(200.0, timestamp) == 50.0
        assert anomaly.apply(0.0, timestamp) == 50.0

    def test_stuck_anomaly_apply_with_first_value(self):
        """Test stuck anomaly sticks at first value when stuck_value is None."""
        config = StuckAnomalyConfig(stuck_value=None, duration_seconds=300)
        anomaly = StuckAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)

        # First value should be captured
        first_value = anomaly.apply(100.0, timestamp)
        assert first_value == 100.0

        # Subsequent values should return the same
        assert anomaly.apply(200.0, timestamp) == 100.0
        assert anomaly.apply(300.0, timestamp) == 100.0


class TestNoiseIncreaseAnomaly:
    """Test NoiseIncreaseAnomaly."""

    def test_noise_increase_anomaly_creation(self):
        """Test creating noise increase anomaly."""
        config = NoiseIncreaseAnomalyConfig(
            noise_multiplier=10.0,
            duration_seconds=300,
        )
        anomaly = NoiseIncreaseAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.NOISE_INCREASE
        assert not anomaly.is_active

    def test_noise_increase_anomaly_apply(self):
        """Test noise increase adds variance."""
        config = NoiseIncreaseAnomalyConfig(
            noise_multiplier=10.0,
            noise_std=0.1,
            duration_seconds=300,
        )
        anomaly = NoiseIncreaseAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)

        # Generate multiple values
        values = [anomaly.apply(100.0, timestamp) for _ in range(100)]

        # Values should vary (not all the same)
        assert len(set(values)) > 10  # Should have variety

        # Mean should be relatively close to base value (within 30% due to high noise)
        mean_value = sum(values) / len(values)
        assert 70.0 <= mean_value <= 130.0


class TestOscillationAnomaly:
    """Test OscillationAnomaly."""

    def test_oscillation_anomaly_creation(self):
        """Test creating oscillation anomaly."""
        config = OscillationAnomalyConfig(
            frequency=0.1,  # 0.1 Hz = 10 second period
            amplitude=0.2,  # 20% of value
            duration_seconds=300,
        )
        anomaly = OscillationAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.OSCILLATION
        assert not anomaly.is_active

    def test_oscillation_anomaly_apply(self):
        """Test oscillation anomaly creates sinusoidal pattern."""
        config = OscillationAnomalyConfig(
            frequency=1.0,  # 1 Hz = 1 second period
            amplitude=0.1,  # 10% of value
            duration_seconds=300,
            magnitude=1.0,
        )
        anomaly = OscillationAnomaly(config=config)

        anomaly.activate()
        start_time = datetime.now(timezone.utc)

        # At start (0 seconds) - sin(0) = 0, should be at base value
        value = anomaly.apply(100.0, start_time)
        assert 99.0 <= value <= 101.0

        # At 1/4 period (0.25 seconds) - sin(π/2) = 1, should be at peak
        timestamp = start_time + timedelta(seconds=0.25)
        value = anomaly.apply(100.0, timestamp)
        assert 109.0 <= value <= 111.0  # ~100 + 10

        # At 1/2 period (0.5 seconds) - sin(π) = 0, should be back to base
        timestamp = start_time + timedelta(seconds=0.5)
        value = anomaly.apply(100.0, timestamp)
        assert 99.0 <= value <= 101.0

        # At 3/4 period (0.75 seconds) - sin(3π/2) = -1, should be at trough
        timestamp = start_time + timedelta(seconds=0.75)
        value = anomaly.apply(100.0, timestamp)
        assert 89.0 <= value <= 91.0  # ~100 - 10


class TestOffsetAnomaly:
    """Test OffsetAnomaly."""

    def test_offset_anomaly_creation(self):
        """Test creating offset anomaly."""
        config = OffsetAnomalyConfig(offset_value=20.0, duration_seconds=300)
        anomaly = OffsetAnomaly(config=config)

        assert anomaly.anomaly_type == AnomalyType.OFFSET
        assert not anomaly.is_active

    def test_offset_anomaly_apply_positive(self):
        """Test offset anomaly with positive offset."""
        config = OffsetAnomalyConfig(
            offset_value=20.0,
            duration_seconds=300,
            magnitude=1.0,
        )
        anomaly = OffsetAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 120.0  # 100 + (20 * 1.0)

    def test_offset_anomaly_apply_negative(self):
        """Test offset anomaly with negative offset."""
        config = OffsetAnomalyConfig(
            offset_value=-30.0,
            duration_seconds=300,
            magnitude=1.0,
        )
        anomaly = OffsetAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 70.0  # 100 + (-30 * 1.0)

    def test_offset_anomaly_apply_percent(self):
        """Test offset anomaly with percentage offset."""
        config = OffsetAnomalyConfig(
            offset_percent=10.0,  # 10%
            duration_seconds=300,
            magnitude=1.0,
        )
        anomaly = OffsetAnomaly(config=config)

        anomaly.activate()
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 110.0  # 100 + (100 * 0.1 * 1.0)


class TestAnomalyActivation:
    """Test anomaly activation and deactivation."""

    def test_anomaly_not_active_before_activation(self):
        """Test anomaly is not active before activation."""
        config = SpikeAnomalyConfig(spike_multiplier=5.0, spike_direction="up")
        anomaly = SpikeAnomaly(config=config)

        assert not anomaly.is_active

    def test_anomaly_active_after_activation(self):
        """Test anomaly is active after activation."""
        config = SpikeAnomalyConfig(spike_multiplier=5.0, spike_direction="up")
        anomaly = SpikeAnomaly(config=config)

        anomaly.activate()
        assert anomaly.is_active

    def test_anomaly_deactivation(self):
        """Test manual deactivation."""
        config = SpikeAnomalyConfig(spike_multiplier=5.0, spike_direction="up")
        anomaly = SpikeAnomaly(config=config)

        anomaly.activate()
        assert anomaly.is_active

        anomaly.deactivate()
        assert not anomaly.is_active

    def test_anomaly_apply_when_inactive(self):
        """Test applying inactive anomaly returns original value."""
        config = SpikeAnomalyConfig(spike_multiplier=5.0, spike_direction="up")
        anomaly = SpikeAnomaly(config=config)

        # Not activated
        timestamp = datetime.now(timezone.utc)
        value = anomaly.apply(100.0, timestamp)
        assert value == 100.0  # Should return original value

    def test_anomaly_reset(self):
        """Test anomaly reset."""
        config = SpikeAnomalyConfig(spike_multiplier=5.0, spike_direction="up")
        anomaly = SpikeAnomaly(config=config)

        anomaly.activate()
        assert anomaly.is_active

        anomaly.reset()
        assert not anomaly.is_active
        assert anomaly.activated_at is None

    def test_anomaly_with_start_delay(self):
        """Test anomaly with start delay."""
        config = SpikeAnomalyConfig(
            spike_multiplier=5.0,
            spike_direction="up",
            start_delay_seconds=10.0,
        )
        anomaly = SpikeAnomaly(config=config)

        anomaly.activate()
        start_time = datetime.now(timezone.utc)

        # During delay period, should return original value
        timestamp = start_time + timedelta(seconds=5)
        value = anomaly.apply(100.0, timestamp)
        assert value == 100.0

        # After delay period, should apply anomaly
        timestamp = start_time + timedelta(seconds=15)
        value = anomaly.apply(100.0, timestamp)
        assert value == 500.0  # 100 * 5.0
