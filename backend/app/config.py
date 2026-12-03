from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "InvoiceIQ"
    database_url: str = f"sqlite:///{ROOT_DIR / 'invoiceiq.db'}"
    storage_dir: Path = ROOT_DIR / "storage"
    max_upload_mb: int = 15
    monetary_tolerance: float = 5.00
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    frontend_origin: str = "http://localhost:5173"
    demo_access_password: str | None = None
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)


settings = Settings()
