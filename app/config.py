from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./data/enterpriseops.db"
    chroma_path: str = "./data/chroma_store"
    collection_name: str = "enterprise_ops_kb"
    audit_log_path: str = "./logs/audit.jsonl"
    relevance_threshold: float = 0.25
    max_retries: int = 3
    retry_backoff_sec: float = 0.25


settings = Settings()
