"""Pattern engines for realistic sensor value generation."""

from building_sensors.patterns.base import PatternConfig, PatternEngine
from building_sensors.patterns.composite import CompositePattern
from building_sensors.patterns.noise import GaussianNoise, RandomWalk
from building_sensors.patterns.temporal import (
    DayOfWeekPattern,
    DayOfWeekPatternConfig,
    OccupancyPattern,
    OccupancyPatternConfig,
    SeasonalPattern,
    SeasonalPatternConfig,
    TimeOfDayPattern,
    TimeOfDayPatternConfig,
)

__all__ = [
    # Base
    "PatternEngine",
    "PatternConfig",
    # Temporal
    "TimeOfDayPattern",
    "TimeOfDayPatternConfig",
    "DayOfWeekPattern",
    "DayOfWeekPatternConfig",
    "SeasonalPattern",
    "SeasonalPatternConfig",
    "OccupancyPattern",
    "OccupancyPatternConfig",
    # Noise
    "GaussianNoise",
    "RandomWalk",
    # Composite
    "CompositePattern",
]
