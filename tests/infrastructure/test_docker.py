import os
import subprocess

import pytest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../"))

def test_docker_compose_valid():
    """
    Validates the docker-compose.yml file using 'docker compose config'.
    This ensures the syntax is correct and all referenced paths exist.
    """
    docker_compose_path = os.path.join(PROJECT_ROOT, "docker-compose.yml")
    assert os.path.exists(docker_compose_path), "docker-compose.yml not found"

    try:
        # Run 'docker compose config' to validate the file
        # We capture output to avoid cluttering test logs, unless it fails
        result = subprocess.run(
            ["docker", "compose", "config"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True
        )
        assert result.returncode == 0
    except subprocess.CalledProcessError as e:
        pytest.fail(f"docker compose config failed:\n{e.stderr}")
    except FileNotFoundError:
        pytest.skip("docker command not found, skipping docker-compose validation")

def test_dockerfiles_exist():
    """
    Verifies that Dockerfiles for all services exist.
    """
    services = [
        "services/anomaly/Dockerfile",
        "services/synthetic_generator/Dockerfile",
        "services/ingestion/Dockerfile",
        "services/alert/Dockerfile",
    ]

    for dockerfile_rel_path in services:
        dockerfile_path = os.path.join(PROJECT_ROOT, dockerfile_rel_path)
        assert os.path.exists(dockerfile_path), f"Dockerfile missing: {dockerfile_rel_path}"

def test_dockerfile_content():
    """
    Basic check to ensure Dockerfiles are not empty and contain essential instructions.
    """
    services = [
        "services/anomaly/Dockerfile",
        "services/synthetic_generator/Dockerfile",
        "services/ingestion/Dockerfile",
        "services/alert/Dockerfile",
    ]

    for dockerfile_rel_path in services:
        dockerfile_path = os.path.join(PROJECT_ROOT, dockerfile_rel_path)
        with open(dockerfile_path, "r") as f:
            content = f.read()
            assert "FROM python" in content
            assert "WORKDIR /app" in content
            assert "COPY requirements.txt" in content
            assert "CMD" in content
