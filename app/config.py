from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    database_path: Path = Path("data/orders.db")
    log_level: str = "INFO"

    fourseller_adapter: str = "csv"
    fourseller_csv_path: Path = Path("data/incoming/4seller_orders.csv")
    fourseller_api_base_url: str = ""
    fourseller_api_token: str = ""
    fourseller_api_orders_path: str = "/orders"
    fourseller_api_timeout_seconds: int = 30

    google_service_account_file: Path = Path("credentials/google-service-account.json")
    google_spreadsheet_id: str = ""
    google_catalog_range: str = "Catalog!A:D"
    google_orders_sheet: str = "Orders"

    print_mode: str = "mock"
    print_command: str = ""
    print_timeout_seconds: int = 120
    allow_mock_print_confirmation: bool = False
    label_download_dir: Path = Path("data/labels")
    http_timeout_seconds: int = 30
    max_retries: int = 3
    processing_stale_seconds: int = 900

    def ensure_directories(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.label_download_dir.mkdir(parents=True, exist_ok=True)
        self.fourseller_csv_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
