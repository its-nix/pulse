#!/usr/bin/env python3
"""
Setup script for Ollama + ThingsBoard AI integration.

This script:
1. Pulls a lightweight LLM model in Ollama (llama3.2:3b)
2. Configures ThingsBoard AI model to use Ollama
3. Creates a rule chain with AI request node for alert insights
"""

import json
import logging
import os
import sys
import time

import requests

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# Configuration
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
THINGSBOARD_URL = os.getenv("THINGSBOARD_URL", "http://localhost:9090")
TB_USERNAME = os.getenv("THINGSBOARD_USERNAME", "tenant@thingsboard.org")
TB_PASSWORD = os.getenv("THINGSBOARD_PASSWORD", "tenant")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")


def pull_ollama_model(model_name: str):
    """Pull an Ollama model."""
    logger.info(f"Pulling Ollama model: {model_name}")
    logger.info("This may take a few minutes on first run...")

    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/pull",
            json={"name": model_name, "stream": False},
            timeout=600  # 10 minutes for model download
        )
        response.raise_for_status()
        logger.info(f"✓ Model {model_name} pulled successfully")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to pull model: {e}")
        return False


def get_thingsboard_token() -> str:
    """Authenticate with ThingsBoard and get JWT token."""
    logger.info("Authenticating with ThingsBoard...")

    try:
        response = requests.post(
            f"{THINGSBOARD_URL}/api/auth/login",
            json={"username": TB_USERNAME, "password": TB_PASSWORD},
            timeout=10
        )
        response.raise_for_status()
        token = response.json()["token"]
        logger.info("✓ Authenticated successfully")
        return token
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to authenticate: {e}")
        sys.exit(1)


def configure_ai_model(token: str, model_name: str):
    """Configure Ollama AI model in ThingsBoard."""
    logger.info("Configuring AI model in ThingsBoard...")

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    ai_model_config = {
        "name": "Ollama Insights Generator",
        "provider": "OLLAMA",
        "enabled": True,
        "configuration": {
            "baseUrl": "http://ollama:11434",  # Docker service name
            "modelId": model_name,
            "temperature": 0.7,
            "maxTokens": 500,
            "topP": 0.9,
        }
    }

    try:
        # Check if model already exists
        response = requests.get(
            f"{THINGSBOARD_URL}/api/aiModels",
            headers=headers,
            timeout=10
        )
        response.raise_for_status()

        existing_models = response.json().get("data", [])
        existing_model = next(
            (m for m in existing_models if m["name"] == "Ollama Insights Generator"),
            None
        )

        if existing_model:
            logger.info("AI model already exists, updating...")
            model_id = existing_model["id"]["id"]
            ai_model_config["id"] = existing_model["id"]

            response = requests.post(
                f"{THINGSBOARD_URL}/api/aiModel",
                headers=headers,
                json=ai_model_config,
                timeout=10
            )
        else:
            logger.info("Creating new AI model...")
            response = requests.post(
                f"{THINGSBOARD_URL}/api/aiModel",
                headers=headers,
                json=ai_model_config,
                timeout=10
            )

        response.raise_for_status()
        logger.info("✓ AI model configured successfully")
        return response.json()
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to configure AI model: {e}")
        logger.error(f"Response: {e.response.text if hasattr(e, 'response') else 'N/A'}")
        return None


def wait_for_service(url: str, service_name: str, max_retries: int = 30):
    """Wait for a service to be ready."""
    logger.info(f"Waiting for {service_name} to be ready...")

    for i in range(max_retries):
        try:
            response = requests.get(url, timeout=5)
            if response.status_code < 500:
                logger.info(f"✓ {service_name} is ready")
                return True
        except requests.exceptions.RequestException:
            pass

        if i < max_retries - 1:
            time.sleep(2)

    logger.error(f"✗ {service_name} not available after {max_retries} retries")
    return False


def main():
    """Main setup flow."""
    logger.info("=== Ollama + ThingsBoard AI Setup ===\n")

    # Wait for services
    if not wait_for_service(f"{OLLAMA_URL}/api/tags", "Ollama"):
        sys.exit(1)

    if not wait_for_service(f"{THINGSBOARD_URL}/login", "ThingsBoard"):
        sys.exit(1)

    # Pull Ollama model
    if not pull_ollama_model(OLLAMA_MODEL):
        logger.error("Failed to pull model, but continuing...")

    # Configure ThingsBoard
    token = get_thingsboard_token()
    ai_model = configure_ai_model(token, OLLAMA_MODEL)

    if ai_model:
        logger.info("\n=== Setup Complete ===")
        logger.info(f"Ollama URL: {OLLAMA_URL}")
        logger.info(f"Model: {OLLAMA_MODEL}")
        logger.info(f"ThingsBoard: {THINGSBOARD_URL}")
        logger.info("\nNext steps:")
        logger.info("1. Create a rule chain with AI request node in ThingsBoard UI")
        logger.info("2. Configure the AI node with prompts for alert insights")
        logger.info("3. Connect alerts to the AI rule chain")
    else:
        logger.error("Setup incomplete - AI model configuration failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
