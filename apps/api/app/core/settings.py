from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    APP_NAME: str = "multi-agent-api"
    APP_SECRET_KEY: str
    DATABASE_URL: str
    # Access token: 30 days
    ACCESS_TOKEN_TTL_SECONDS: int = 60 * 60 * 24 * 30
    # Refresh token: 30 days (can be adjusted separately if needed)
    REFRESH_TOKEN_TTL_SECONDS: int = 60 * 60 * 24 * 30
    JWT_ALGORITHM: str = "HS256"
    CORS_ORIGINS: list[str] = ["http://localhost:3000"]
    OPENAI_API_KEY: str | None = None
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str | None = None
    EXA_API_KEY: str | None = None
    TAVILY_API_KEY: str | None = None
    SERPER_API_KEY: str | None = None
    FIRECRAWL_API_KEY: str | None = None
    ADMIN_EMAILS: list[str] = ["jeetghoshmem@gmail.com"]
    PLAN_CREDITS: dict[str, int] = {"free": 100, "plus": 1000, "pro": 5000}
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "memories"

    REVIEWER_ENABLED: bool = False
    REVIEWER_MODEL: str = "gpt-4o-mini"

    SANDBOX_IMAGE: str = "clawbot-sandbox:latest"
    SANDBOX_TIMEOUT: int = 60
    SANDBOX_MAX_OUTPUT: int = 51200

    LANGSMITH_TRACING: str = "true"
    LANGSMITH_ENDPOINT: str = "https://api.smith.langchain.com"
    LANGSMITH_API_KEY: str | None = None
    LANGSMITH_PROJECT: str = "clawbot"

    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/auth/google/callback"
    FRONTEND_URL: str = "http://localhost:3000"
    APP_GMAIL_SENDER: str = "jeetghoshmem@gmail.com"
    TUNNEL_URL: str | None = None
    google_api_key: str | None = None

    STEEL_API_KEY: str | None = None
    STEEL_BASE_URL: str = "https://api.steel.dev"
    STEEL_SESSION_TIMEOUT: int = 900

    # LLM used internally by the browser-use agent for vision/reasoning.
    # Defaults to the global OpenAI config. Override to use a different provider.
    BROWSER_USE_PROVIDER: str = "openai"
    BROWSER_USE_MODEL: str = "gpt-4o"
    BROWSER_TASK_TIMEOUT_SECONDS: int = 120


settings = Settings()  # pyright: ignore[reportCallIssue]

