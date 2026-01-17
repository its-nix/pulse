"""Base pattern engine abstraction."""

from abc import ABC, abstractmethod
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PatternConfig(BaseModel):
    """Base configuration for pattern engines."""

    model_config = ConfigDict(frozen=True)

    weight: float = Field(
        default=1.0,
        ge=0.0,
        le=2.0,
        description="Weight of this pattern's effect (0=none, 1=full, 2=double)",
    )
    enabled: bool = Field(default=True, description="Whether this pattern is active")


class PatternEngine(ABC):
    """Abstract base class for pattern generators.

    Pattern engines modify sensor values based on various factors
    like time of day, day of week, occupancy, etc.

    The main method is `compute_factor()` which returns a multiplicative
    factor to apply to the base value. A factor of 1.0 means no change.
    """

    def __init__(self, config: PatternConfig | None = None) -> None:
        """Initialize the pattern engine.

        Args:
            config: Optional pattern configuration. Uses defaults if not provided.
        """
        self._config = config or PatternConfig()

    @property
    def weight(self) -> float:
        """Get the pattern weight."""
        return self._config.weight

    @property
    def enabled(self) -> bool:
        """Check if the pattern is enabled."""
        return self._config.enabled

    @property
    @abstractmethod
    def pattern_type(self) -> str:
        """Return the type identifier for this pattern."""
        ...

    @abstractmethod
    def compute_factor(self, timestamp: datetime) -> float:
        """Compute the modification factor for the given timestamp.

        This is the core method that subclasses must implement.
        It should return a factor that will be applied to the base value.

        Args:
            timestamp: The timestamp to compute the factor for.

        Returns:
            A multiplicative factor. 1.0 means no change, 0.5 means halve,
            2.0 means double, etc.
        """
        ...

    def apply(self, base_value: float, timestamp: datetime) -> float:
        """Apply the pattern to a base value.

        This method handles the weight and enabled state, then applies
        the computed factor to the base value.

        Args:
            base_value: The original sensor value.
            timestamp: The timestamp for the reading.

        Returns:
            The modified sensor value.
        """
        if not self._config.enabled:
            return base_value

        factor = self.compute_factor(timestamp)

        # Apply weight: interpolate between 1.0 (no effect) and factor
        weighted_factor = 1.0 + (factor - 1.0) * self._config.weight

        return base_value * weighted_factor

    def reset(self) -> None:
        """Reset any internal state.

        Override in subclasses that maintain state.
        """
        pass

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(weight={self.weight}, enabled={self.enabled})"
