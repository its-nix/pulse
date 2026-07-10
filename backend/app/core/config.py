"""Application settings, loaded from environment / .env."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://pdm:pdm@localhost:5432/pdm"
    session_ttl_minutes: int = 480
    env: str = "dev"
    sim_seed: int = 20260709
    simulator_enabled: bool = True
    tick_seconds: int = 60
    live_tick_seconds: float = 2.0
    forecast_minutes: int = 10


settings = Settings()
