"""Topology loader for building configuration from YAML/JSON."""

import json
from pathlib import Path
from typing import Any

from building_sensors.core.exceptions import ConfigurationError
from building_sensors.models.topology import BuildingConfig

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore


class TopologyLoader:
    """Load building topology from YAML or JSON files.

    Supports loading building configuration including floors, zones,
    and system specifications from external files.
    """

    @staticmethod
    def from_yaml(file_path: str | Path) -> BuildingConfig:
        """Load building topology from YAML file.

        Args:
            file_path: Path to YAML file.

        Returns:
            BuildingConfig instance.

        Raises:
            ConfigurationError: If file cannot be loaded or parsed.
            ImportError: If PyYAML is not installed.
        """
        if yaml is None:
            raise ImportError(
                "PyYAML is required to load YAML files. "
                "Install with: pip install building-sensors[yaml]"
            )

        path = Path(file_path)
        if not path.exists():
            raise ConfigurationError(f"File not found: {file_path}")

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            return BuildingConfig.model_validate(data)
        except yaml.YAMLError as e:
            raise ConfigurationError(f"Failed to parse YAML: {e}") from e
        except Exception as e:
            raise ConfigurationError(f"Failed to load topology: {e}") from e

    @staticmethod
    def from_json(file_path: str | Path) -> BuildingConfig:
        """Load building topology from JSON file.

        Args:
            file_path: Path to JSON file.

        Returns:
            BuildingConfig instance.

        Raises:
            ConfigurationError: If file cannot be loaded or parsed.
        """
        path = Path(file_path)
        if not path.exists():
            raise ConfigurationError(f"File not found: {file_path}")

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return BuildingConfig.model_validate(data)
        except json.JSONDecodeError as e:
            raise ConfigurationError(f"Failed to parse JSON: {e}") from e
        except Exception as e:
            raise ConfigurationError(f"Failed to load topology: {e}") from e

    @staticmethod
    def from_dict(data: dict[str, Any]) -> BuildingConfig:
        """Load building topology from dictionary.

        Args:
            data: Dictionary containing building configuration.

        Returns:
            BuildingConfig instance.

        Raises:
            ConfigurationError: If validation fails.
        """
        try:
            return BuildingConfig.model_validate(data)
        except Exception as e:
            raise ConfigurationError(f"Failed to validate topology: {e}") from e

    @staticmethod
    def to_yaml(building_config: BuildingConfig, file_path: str | Path) -> None:
        """Save building topology to YAML file.

        Args:
            building_config: BuildingConfig to save.
            file_path: Path to save YAML file.

        Raises:
            ConfigurationError: If file cannot be written.
            ImportError: If PyYAML is not installed.
        """
        if yaml is None:
            raise ImportError(
                "PyYAML is required to save YAML files. "
                "Install with: pip install building-sensors[yaml]"
            )

        path = Path(file_path)
        try:
            with open(path, "w", encoding="utf-8") as f:
                yaml.safe_dump(
                    building_config.model_dump(mode="json"),
                    f,
                    default_flow_style=False,
                    sort_keys=False,
                )
        except Exception as e:
            raise ConfigurationError(f"Failed to save topology: {e}") from e

    @staticmethod
    def to_json(building_config: BuildingConfig, file_path: str | Path) -> None:
        """Save building topology to JSON file.

        Args:
            building_config: BuildingConfig to save.
            file_path: Path to save JSON file.

        Raises:
            ConfigurationError: If file cannot be written.
        """
        path = Path(file_path)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(
                    building_config.model_dump(mode="json"),
                    f,
                    indent=2,
                    ensure_ascii=False,
                )
        except Exception as e:
            raise ConfigurationError(f"Failed to save topology: {e}") from e
