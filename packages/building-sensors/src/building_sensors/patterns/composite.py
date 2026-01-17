"""Composite pattern for combining multiple patterns."""

from datetime import datetime

from building_sensors.patterns.base import PatternConfig, PatternEngine


class CompositePattern(PatternEngine):
    """Combines multiple patterns into a single pattern.

    Patterns can be combined multiplicatively (default) or additively.

    Multiplicative: Each pattern's factor is multiplied together.
        result = base * factor1 * factor2 * factor3

    Additive: Factors are summed and offset from 1.0.
        result = base * (1 + (factor1-1) + (factor2-1) + (factor3-1))

    Example:
        composite = CompositePattern([
            TimeOfDayPattern(),
            DayOfWeekPattern(),
            GaussianNoise(),
        ])
        # All patterns applied in sequence
    """

    def __init__(
        self,
        patterns: list[PatternEngine] | None = None,
        mode: str = "multiplicative",
        config: PatternConfig | None = None,
    ) -> None:
        """Initialize composite pattern.

        Args:
            patterns: List of patterns to combine.
            mode: Combination mode ('multiplicative' or 'additive').
            config: Optional pattern configuration.
        """
        super().__init__(config)
        self._patterns: list[PatternEngine] = patterns or []
        self._mode = mode

        if mode not in ("multiplicative", "additive"):
            raise ValueError(f"Invalid mode: {mode}. Use 'multiplicative' or 'additive'")

    @property
    def pattern_type(self) -> str:
        return "composite"

    @property
    def patterns(self) -> list[PatternEngine]:
        """Get the list of child patterns."""
        return self._patterns.copy()

    @property
    def mode(self) -> str:
        """Get the combination mode."""
        return self._mode

    def add_pattern(self, pattern: PatternEngine) -> None:
        """Add a pattern to the composite."""
        self._patterns.append(pattern)

    def remove_pattern(self, pattern: PatternEngine) -> bool:
        """Remove a pattern from the composite."""
        try:
            self._patterns.remove(pattern)
            return True
        except ValueError:
            return False

    def clear_patterns(self) -> None:
        """Remove all patterns."""
        self._patterns.clear()

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute combined factor from all patterns."""
        if not self._patterns:
            return 1.0

        if self._mode == "multiplicative":
            result = 1.0
            for pattern in self._patterns:
                if pattern.enabled:
                    result *= pattern.compute_factor(timestamp)
            return result
        else:  # additive
            result = 0.0
            for pattern in self._patterns:
                if pattern.enabled:
                    result += pattern.compute_factor(timestamp) - 1.0
            return 1.0 + result

    def apply(self, base_value: float, timestamp: datetime) -> float:
        """Apply all patterns to the base value.

        This method respects each pattern's weight and enabled state.
        """
        if not self.enabled:
            return base_value

        value = base_value
        for pattern in self._patterns:
            value = pattern.apply(value, timestamp)

        return value

    def reset(self) -> None:
        """Reset all child patterns."""
        for pattern in self._patterns:
            pattern.reset()

    def __len__(self) -> int:
        return len(self._patterns)

    def __iter__(self):
        return iter(self._patterns)

    def __repr__(self) -> str:
        pattern_types = [p.pattern_type for p in self._patterns]
        return f"CompositePattern(mode={self._mode!r}, patterns={pattern_types})"
