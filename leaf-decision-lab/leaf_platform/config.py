"""Runtime settings for the LEAF Command Platform."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_debug: bool = True
    runtime_db_path: str = "runtime/leaf_command.db"

    # Scenario shown first. "country-<ISO3>" builds from the hackathon data
    # (e.g. country-MOZ). Others: global_highest_need (default), global_retention_cliff, demo.
    default_scenario_id: str = "global_highest_need"
    max_uploaded_scenarios: int = 50
    max_upload_bytes: int = 300_000
    # Wall-clock budget for a robustness run. It stops early and says so,
    # instead of timing out on a small host.
    monte_carlo_time_budget_s: float = 20.0
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_timeout_seconds: float = 20.0

    # Meta credentials are intentionally optional. The hackathon build is preview-only.
    meta_whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_live_send_enabled: bool = False

    @property
    def has_groq(self) -> bool:
        return bool(self.groq_api_key)

    @property
    def has_whatsapp(self) -> bool:
        return bool(self.meta_whatsapp_token and self.whatsapp_phone_number_id)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
settings = Settings()
