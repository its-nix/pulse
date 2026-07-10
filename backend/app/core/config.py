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

    # Notification maintenance job (Plan 5 Task 6, PRD §6.2): releases
    # quiet-hours-queued deliveries and escalates unacknowledged critical
    # alerts. Its own cadence, independent of tick/forecast — 5 minutes is
    # frequent enough that a quiet-hours release (a fixed clock boundary,
    # 06:30 Israel) and a 2h escalation deadline both land within a few
    # minutes of when they're due.
    notify_maintenance_minutes: int = 5

    # LLM narration (Plan 5 Task 5, spec §4.5): OpenAI-compatible chat
    # completions via OpenCode. Empty api key -> narration falls back to
    # TemplateNarrator silently (demo must not require the key).
    opencode_api_key: str = ""
    opencode_base_url: str = "https://opencode.ai/zen/v1"
    opencode_model: str = "opencode/big-pickle"


settings = Settings()
