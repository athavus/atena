
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # App
    PROJECT_NAME: str = "API de Correção de Redação ENEM"
    VERSION: str = "1.0.0"
    ALLOWED_ORIGINS: str = "*"
    
    # Auth
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 525600 # 1 ano para facilitar uso no Mobile
    
    # Database
    DATABASE_URL: str
    POSTGRES_USER: str = "admin"
    POSTGRES_PASSWORD: str = "supersecret"
    POSTGRES_DB: str = "enem_correcoes_db"

    # Worker / Celery
    CELERY_BROKER_URL: str
    CELERY_RESULT_BACKEND: str | None = None
    
    # LLM Keys & Routing
    GOOGLE_API_KEY: str | None = None
    GROQ_API_KEY: str | None = None
    MISTRAL_API_KEY: str | None = None
    OPENROUTER_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None
    PPLX_API_KEY: str | None = None
    LLM_PROVIDER: str = "google"
    LLM_MODEL: str = "gemini-2.0-flash"
    LLM_RERANKER_MODEL: str | None = None
    ENABLE_ORDINAL_CALIBRATION: bool = True
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    MISTRAL_MODEL: str = "mistral-medium-latest"
    OPENROUTER_MODEL: str = "meta-llama/llama-3.3-70b-instruct:free"
    OPENAI_MODEL: str = "gpt-4o-mini"
    PPLX_MODEL: str = "sonar"
    LLM_FALLBACK_ORDER: str = "google,groq,mistral,openrouter,openai,perplexity"
    CIRCUIT_BREAKER_THRESHOLD: int = 3
    CIRCUIT_BREAKER_RECOVERY_SEC: int = 60
    LLM_MAX_CONCURRENCY: int = 2

    model_config = SettingsConfigDict(case_sensitive=True, env_file=".env")

settings = Settings()
