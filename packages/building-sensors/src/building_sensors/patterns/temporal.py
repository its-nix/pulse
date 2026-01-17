"""Temporal pattern engines for time-based sensor value modification."""

import math
from datetime import datetime

from pydantic import Field

from building_sensors.patterns.base import PatternConfig, PatternEngine


class TimeOfDayPatternConfig(PatternConfig):
    """Configuration for time-of-day pattern."""

    peak_hour: int = Field(
        default=14,
        ge=0,
        le=23,
        description="Hour of day when pattern reaches peak (0-23)",
    )
    peak_factor: float = Field(
        default=1.3,
        ge=0.1,
        le=3.0,
        description="Factor applied at peak hour",
    )
    trough_factor: float = Field(
        default=0.7,
        ge=0.1,
        le=3.0,
        description="Factor applied at trough (12 hours from peak)",
    )


class TimeOfDayPattern(PatternEngine):
    """Sinusoidal pattern based on time of day.

    Creates a smooth curve that peaks at a specified hour and
    reaches its minimum 12 hours later.

    Useful for:
    - Power consumption (peak in afternoon)
    - CO2 levels (peak during occupied hours)
    - Temperature setpoints
    """

    def __init__(self, config: TimeOfDayPatternConfig | None = None) -> None:
        self._tod_config = config or TimeOfDayPatternConfig()
        super().__init__(self._tod_config)

    @property
    def pattern_type(self) -> str:
        return "time_of_day"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute factor based on hour of day using a cosine curve."""
        # Get fractional hour (0.0 - 24.0)
        hour = timestamp.hour + timestamp.minute / 60.0

        # Compute phase offset from peak hour
        # Cosine peaks at 0, so we shift so peak_hour corresponds to phase 0
        phase = (hour - self._tod_config.peak_hour) / 24.0 * 2 * math.pi

        # Compute amplitude and midpoint
        amplitude = (self._tod_config.peak_factor - self._tod_config.trough_factor) / 2
        midpoint = (self._tod_config.peak_factor + self._tod_config.trough_factor) / 2

        # Cosine curve centered on midpoint
        return midpoint + amplitude * math.cos(phase)


class DayOfWeekPatternConfig(PatternConfig):
    """Configuration for day-of-week pattern."""

    weekday_factor: float = Field(
        default=1.0,
        ge=0.0,
        le=2.0,
        description="Factor for weekdays (Mon-Fri)",
    )
    weekend_factor: float = Field(
        default=0.3,
        ge=0.0,
        le=2.0,
        description="Factor for weekends (Sat-Sun)",
    )
    friday_factor: float | None = Field(
        default=None,
        ge=0.0,
        le=2.0,
        description="Optional separate factor for Friday",
    )


class DayOfWeekPattern(PatternEngine):
    """Pattern based on weekday vs weekend.

    Applies different factors for weekdays and weekends,
    with optional special handling for Fridays.

    Useful for:
    - Occupancy-related sensors
    - Energy consumption
    - HVAC operation
    """

    def __init__(self, config: DayOfWeekPatternConfig | None = None) -> None:
        self._dow_config = config or DayOfWeekPatternConfig()
        super().__init__(self._dow_config)

    @property
    def pattern_type(self) -> str:
        return "day_of_week"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute factor based on day of week."""
        weekday = timestamp.weekday()  # Monday=0, Sunday=6

        if weekday >= 5:  # Saturday or Sunday
            return self._dow_config.weekend_factor
        elif weekday == 4 and self._dow_config.friday_factor is not None:
            return self._dow_config.friday_factor
        else:
            return self._dow_config.weekday_factor


class SeasonalPatternConfig(PatternConfig):
    """Configuration for seasonal pattern."""

    summer_factor: float = Field(
        default=1.2,
        ge=0.1,
        le=3.0,
        description="Factor for summer months (Jun-Aug)",
    )
    winter_factor: float = Field(
        default=0.8,
        ge=0.1,
        le=3.0,
        description="Factor for winter months (Dec-Feb)",
    )
    transition_factor: float = Field(
        default=1.0,
        ge=0.1,
        le=3.0,
        description="Factor for spring/fall transition months",
    )
    hemisphere: str = Field(
        default="northern",
        pattern="^(northern|southern)$",
        description="Hemisphere for season calculation",
    )


class SeasonalPattern(PatternEngine):
    """Pattern based on season/month.

    Applies different factors for summer, winter, and transition seasons.
    Supports both northern and southern hemisphere.

    Useful for:
    - HVAC cooling/heating loads
    - Daylight sensor readings
    - Solar panel output
    """

    # Month ranges for northern hemisphere
    SUMMER_MONTHS = {6, 7, 8}
    WINTER_MONTHS = {12, 1, 2}

    def __init__(self, config: SeasonalPatternConfig | None = None) -> None:
        self._seasonal_config = config or SeasonalPatternConfig()
        super().__init__(self._seasonal_config)

    @property
    def pattern_type(self) -> str:
        return "seasonal"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute factor based on month/season."""
        month = timestamp.month

        # Adjust for southern hemisphere
        if self._seasonal_config.hemisphere == "southern":
            month = (month + 6 - 1) % 12 + 1

        if month in self.SUMMER_MONTHS:
            return self._seasonal_config.summer_factor
        elif month in self.WINTER_MONTHS:
            return self._seasonal_config.winter_factor
        else:
            return self._seasonal_config.transition_factor


class OccupancyPatternConfig(PatternConfig):
    """Configuration for occupancy-correlated pattern."""

    occupied_factor: float = Field(
        default=1.0,
        ge=0.1,
        le=3.0,
        description="Factor during occupied hours",
    )
    unoccupied_factor: float = Field(
        default=0.2,
        ge=0.0,
        le=1.0,
        description="Factor during unoccupied hours",
    )
    ramp_up_hours: float = Field(
        default=1.0,
        ge=0.0,
        le=4.0,
        description="Hours to ramp up from unoccupied to occupied",
    )
    ramp_down_hours: float = Field(
        default=2.0,
        ge=0.0,
        le=4.0,
        description="Hours to ramp down from occupied to unoccupied",
    )
    occupied_start: int = Field(
        default=8,
        ge=0,
        le=23,
        description="Start hour of occupied period",
    )
    occupied_end: int = Field(
        default=18,
        ge=0,
        le=23,
        description="End hour of occupied period",
    )
    weekend_occupied: bool = Field(
        default=False,
        description="Whether building is occupied on weekends",
    )


class OccupancyPattern(PatternEngine):
    """Pattern correlated with building occupancy.

    Models the gradual ramp-up and ramp-down of sensor values
    as the building transitions between occupied and unoccupied states.

    Useful for:
    - CO2 levels
    - Power consumption
    - HVAC loads
    - Lighting levels
    """

    def __init__(self, config: OccupancyPatternConfig | None = None) -> None:
        self._occ_config = config or OccupancyPatternConfig()
        super().__init__(self._occ_config)

    @property
    def pattern_type(self) -> str:
        return "occupancy"

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute factor based on occupancy state."""
        # Check weekend
        if timestamp.weekday() >= 5 and not self._occ_config.weekend_occupied:
            return self._occ_config.unoccupied_factor

        hour = timestamp.hour + timestamp.minute / 60.0
        start = self._occ_config.occupied_start
        end = self._occ_config.occupied_end
        ramp_up = self._occ_config.ramp_up_hours
        ramp_down = self._occ_config.ramp_down_hours

        occupied = self._occ_config.occupied_factor
        unoccupied = self._occ_config.unoccupied_factor

        # During ramp-up period
        if start - ramp_up <= hour < start:
            progress = (hour - (start - ramp_up)) / ramp_up
            return unoccupied + (occupied - unoccupied) * progress

        # During occupied period
        if start <= hour < end:
            return occupied

        # During ramp-down period
        if end <= hour < end + ramp_down:
            progress = (hour - end) / ramp_down
            return occupied + (unoccupied - occupied) * progress

        # Unoccupied
        return unoccupied
