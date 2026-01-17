"""Custom exceptions for the building-sensors package."""


class BuildingSensorsError(Exception):
    """Base exception for all building-sensors errors."""

    pass


class SensorError(BuildingSensorsError):
    """Error related to sensor operations."""

    def __init__(self, sensor_id: str, message: str) -> None:
        self.sensor_id = sensor_id
        super().__init__(f"Sensor '{sensor_id}': {message}")


class SensorNotFoundError(SensorError):
    """Raised when a sensor is not found."""

    def __init__(self, sensor_id: str) -> None:
        super().__init__(sensor_id, "not found")


class SensorAlreadyExistsError(SensorError):
    """Raised when attempting to create a sensor that already exists."""

    def __init__(self, sensor_id: str) -> None:
        super().__init__(sensor_id, "already exists")


class StreamingError(BuildingSensorsError):
    """Error related to streaming operations."""

    pass


class StreamingConnectionError(StreamingError):
    """Error connecting to streaming service."""

    def __init__(self, protocol: str, message: str) -> None:
        self.protocol = protocol
        super().__init__(f"{protocol} connection error: {message}")


class StreamingPublishError(StreamingError):
    """Error publishing to streaming service."""

    def __init__(self, protocol: str, message: str) -> None:
        self.protocol = protocol
        super().__init__(f"{protocol} publish error: {message}")


class ConfigurationError(BuildingSensorsError):
    """Error related to configuration."""

    pass


class TopologyError(ConfigurationError):
    """Error loading or validating building topology."""

    pass


class PatternError(BuildingSensorsError):
    """Error related to pattern operations."""

    pass


class AnomalyError(BuildingSensorsError):
    """Error related to anomaly operations."""

    pass


class AnomalyNotFoundError(AnomalyError):
    """Raised when an anomaly is not found."""

    def __init__(self, anomaly_id: str) -> None:
        self.anomaly_id = anomaly_id
        super().__init__(f"Anomaly '{anomaly_id}' not found")


class GeneratorError(BuildingSensorsError):
    """Error related to generator operations."""

    pass


class GeneratorNotRunningError(GeneratorError):
    """Raised when generator is not running."""

    def __init__(self) -> None:
        super().__init__("Generator is not running")


class GeneratorAlreadyRunningError(GeneratorError):
    """Raised when generator is already running."""

    def __init__(self) -> None:
        super().__init__("Generator is already running")
