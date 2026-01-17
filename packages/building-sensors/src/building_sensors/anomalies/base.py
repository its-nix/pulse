"""Base anomaly injector abstraction."""

import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from building_sensors.core.types import AnomalyType


class AnomalyConfig(BaseModel):
    """Base configuration for anomaly injectors."""

    model_config = ConfigDict(frozen=False)

    anomaly_id: str = Field(
        default_factory=lambda: str(uuid.uuid4())[:8],
        description="Unique identifier for this anomaly instance",
    )
    duration_seconds: float | None = Field(
        default=None,
        ge=0,
        description="Duration in seconds (None = indefinite)",
    )
    magnitude: float = Field(
        default=1.0,
        ge=0,
        le=10,
        description="Magnitude/severity of the anomaly (1.0 = normal)",
    )
    start_delay_seconds: float = Field(
        default=0,
        ge=0,
        description="Delay before anomaly activates",
    )


class AnomalyInjector(ABC):
    """Abstract base class for anomaly injection.

    Anomalies modify sensor values to simulate various failure modes,
    calibration issues, or environmental conditions.

    Lifecycle:
    1. Create anomaly with configuration
    2. Call activate() to start the anomaly
    3. Anomaly applies to values via apply() method
    4. Anomaly auto-deactivates after duration (if set)
    5. Or call deactivate() to stop manually
    """

    def __init__(self, config: AnomalyConfig | None = None) -> None:
        """Initialize the anomaly injector.

        Args:
            config: Optional anomaly configuration.
        """
        self._config = config or AnomalyConfig()
        self._is_active = False
        self._activated_at: datetime | None = None
        self._application_count = 0

    @property
    def anomaly_id(self) -> str:
        """Get the unique anomaly ID."""
        return self._config.anomaly_id

    @property
    @abstractmethod
    def anomaly_type(self) -> AnomalyType:
        """Get the type of this anomaly."""
        ...

    @property
    def config(self) -> AnomalyConfig:
        """Get the anomaly configuration."""
        return self._config

    @property
    def magnitude(self) -> float:
        """Get the anomaly magnitude."""
        return self._config.magnitude

    @property
    def duration_seconds(self) -> float | None:
        """Get the anomaly duration."""
        return self._config.duration_seconds

    @property
    def is_active(self) -> bool:
        """Check if the anomaly is currently active.

        Accounts for duration expiration if set.
        """
        if not self._is_active:
            return False

        if self._config.duration_seconds is None:
            return True

        # Check if duration has elapsed
        if self._activated_at is not None:
            now = datetime.now(timezone.utc)
            elapsed = (now - self._activated_at).total_seconds()

            # Account for start delay
            effective_start = self._config.start_delay_seconds
            if elapsed < effective_start:
                return False  # Still in delay period

            if elapsed - effective_start > self._config.duration_seconds:
                self._is_active = False

        return self._is_active

    @property
    def activated_at(self) -> datetime | None:
        """Get activation timestamp."""
        return self._activated_at

    @property
    def expires_at(self) -> datetime | None:
        """Get expiration timestamp if duration is set."""
        if self._activated_at is None or self._config.duration_seconds is None:
            return None

        from datetime import timedelta

        total_duration = (
            self._config.start_delay_seconds + self._config.duration_seconds
        )
        return self._activated_at + timedelta(seconds=total_duration)

    @property
    def time_remaining(self) -> float | None:
        """Get remaining time in seconds, or None if indefinite."""
        if self._config.duration_seconds is None:
            return None

        expires = self.expires_at
        if expires is None:
            return None

        now = datetime.now(timezone.utc)
        remaining = (expires - now).total_seconds()
        return max(0, remaining)

    @property
    def application_count(self) -> int:
        """Get number of times this anomaly has been applied."""
        return self._application_count

    def activate(self) -> None:
        """Activate the anomaly."""
        self._is_active = True
        self._activated_at = datetime.now(timezone.utc)
        self._application_count = 0

    def deactivate(self) -> None:
        """Deactivate the anomaly."""
        self._is_active = False

    def reset(self) -> None:
        """Reset the anomaly to initial state."""
        self._is_active = False
        self._activated_at = None
        self._application_count = 0

    @abstractmethod
    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        """Apply the anomaly effect to a value.

        Subclasses implement the specific anomaly behavior here.

        Args:
            value: The original sensor value.
            timestamp: The reading timestamp.

        Returns:
            The modified value.
        """
        ...

    def apply(self, value: float, timestamp: datetime) -> float:
        """Apply the anomaly to a sensor value.

        This is the main entry point for applying anomalies.
        It handles the active state check and delegates to _apply_anomaly.

        Args:
            value: The original sensor value.
            timestamp: The reading timestamp.

        Returns:
            The modified value, or original if not active.
        """
        if not self.is_active:
            return value

        # Check start delay
        if self._activated_at is not None:
            elapsed = (timestamp - self._activated_at).total_seconds()
            if elapsed < self._config.start_delay_seconds:
                return value

        self._application_count += 1
        return self._apply_anomaly(value, timestamp)

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"id={self.anomaly_id!r}, "
            f"type={self.anomaly_type.value!r}, "
            f"active={self.is_active})"
        )
