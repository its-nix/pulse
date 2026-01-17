"""Unit tests for pattern engines."""

from datetime import datetime

import pytest

from building_sensors.patterns.noise import (
    GaussianNoise,
    GaussianNoiseConfig,
    RandomWalk,
    RandomWalkConfig,
)
from building_sensors.patterns.temporal import (
    DayOfWeekPattern,
    DayOfWeekPatternConfig,
    SeasonalPattern,
    SeasonalPatternConfig,
    TimeOfDayPattern,
    TimeOfDayPatternConfig,
)


class TestTimeOfDayPattern:
    """Test TimeOfDayPattern."""

    def test_time_of_day_pattern_creation(self):
        """Test creating time-of-day pattern."""
        config = TimeOfDayPatternConfig(peak_hour=14, peak_factor=1.2, trough_factor=0.8)
        pattern = TimeOfDayPattern(config)

        assert pattern._tod_config.peak_hour == 14
        assert pattern._tod_config.peak_factor == 1.2
        assert pattern._tod_config.trough_factor == 0.8

    def test_time_of_day_pattern_at_peak(self):
        """Test pattern at peak hour."""
        config = TimeOfDayPatternConfig(peak_hour=14, peak_factor=1.2, trough_factor=0.8)
        pattern = TimeOfDayPattern(config)
        timestamp = datetime(2024, 6, 15, 14, 0, 0)  # 2 PM

        value = pattern.apply(100.0, timestamp)

        # At peak, should be higher than base
        assert value > 100.0

    def test_time_of_day_pattern_at_trough(self):
        """Test pattern at trough hour."""
        config = TimeOfDayPatternConfig(peak_hour=14, peak_factor=1.2, trough_factor=0.8)
        pattern = TimeOfDayPattern(config)
        timestamp = datetime(2024, 6, 15, 2, 0, 0)  # 2 AM (12 hours from peak)

        value = pattern.apply(100.0, timestamp)

        # At trough, should be lower than base
        assert value < 100.0


class TestDayOfWeekPattern:
    """Test DayOfWeekPattern."""

    def test_day_of_week_pattern_weekday(self):
        """Test pattern on weekday."""
        config = DayOfWeekPatternConfig(weekday_factor=1.0, weekend_factor=0.5)
        pattern = DayOfWeekPattern(config)
        weekday = datetime(2024, 6, 17, 12, 0, 0)  # Monday

        value = pattern.apply(100.0, weekday)

        assert value == 100.0  # Weekday factor 1.0

    def test_day_of_week_pattern_weekend(self):
        """Test pattern on weekend."""
        config = DayOfWeekPatternConfig(weekday_factor=1.0, weekend_factor=0.5)
        pattern = DayOfWeekPattern(config)
        weekend = datetime(2024, 6, 15, 12, 0, 0)  # Saturday

        value = pattern.apply(100.0, weekend)

        assert value == 50.0  # Weekend factor 0.5


class TestSeasonalPattern:
    """Test SeasonalPattern."""

    def test_seasonal_pattern_summer(self):
        """Test pattern in summer."""
        config = SeasonalPatternConfig(summer_factor=1.2, winter_factor=0.8)
        pattern = SeasonalPattern(config)
        summer = datetime(2024, 7, 15, 12, 0, 0)  # July (summer)

        value = pattern.apply(100.0, summer)

        assert value == 120.0  # Summer factor 1.2

    def test_seasonal_pattern_winter(self):
        """Test pattern in winter."""
        config = SeasonalPatternConfig(summer_factor=1.2, winter_factor=0.8)
        pattern = SeasonalPattern(config)
        winter = datetime(2024, 1, 15, 12, 0, 0)  # January (winter)

        value = pattern.apply(100.0, winter)

        assert value == 80.0  # Winter factor 0.8


class TestGaussianNoise:
    """Test GaussianNoise pattern."""

    def test_gaussian_noise_creation(self):
        """Test creating Gaussian noise."""
        config = GaussianNoiseConfig(std_factor=0.1)
        noise = GaussianNoise(config)

        assert noise._noise_config.std_factor == 0.1

    def test_gaussian_noise_apply(self):
        """Test applying Gaussian noise."""
        config = GaussianNoiseConfig(std_factor=0.01, seed=42)  # 1% noise
        noise = GaussianNoise(config)

        # Generate multiple values
        values = [noise.apply(100.0, datetime.now()) for _ in range(100)]

        # Values should be close to 100 but with some variance
        mean_value = sum(values) / len(values)
        assert 99.0 <= mean_value <= 101.0  # Noise shouldn't shift mean significantly

    def test_gaussian_noise_with_seed(self):
        """Test that seed produces deterministic noise."""
        config1 = GaussianNoiseConfig(std_factor=0.1, seed=42)
        config2 = GaussianNoiseConfig(std_factor=0.1, seed=42)
        noise1 = GaussianNoise(config1)
        noise2 = GaussianNoise(config2)
        timestamp = datetime(2024, 6, 15, 12, 0, 0)

        value1 = noise1.apply(100.0, timestamp)
        value2 = noise2.apply(100.0, timestamp)

        assert value1 == value2  # Same seed should produce same noise


class TestRandomWalk:
    """Test RandomWalk pattern."""

    def test_random_walk_creation(self):
        """Test creating random walk."""
        config = RandomWalkConfig(step_size=0.05, mean_reversion=0.1, bounds=(0.8, 1.2))
        walk = RandomWalk(config)

        assert walk._walk_config.step_size == 0.05
        assert walk._walk_config.mean_reversion == 0.1
        assert walk._walk_config.bounds == (0.8, 1.2)

    def test_random_walk_apply(self):
        """Test applying random walk."""
        config = RandomWalkConfig(step_size=0.01, mean_reversion=0.1, bounds=(0.9, 1.1), seed=42)
        walk = RandomWalk(config)
        timestamp = datetime.now()

        # Apply multiple times
        value = 100.0
        for _ in range(10):
            value = walk.apply(value, timestamp)

        # Value should have drifted but still be within bounds
        assert 90.0 <= value <= 110.0
