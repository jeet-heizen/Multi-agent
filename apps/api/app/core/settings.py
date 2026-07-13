from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    APP_NAME: str = "multi-agent-api"
    APP_SECRET_KEY: str
    DATABASE_URL: str
    APP_BASE_URL: str = "http://localhost:8000"  # self-referencing base URL for builder agent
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

    # Plan USD allowances per month (replaces credits)
    PLAN_USD_ALLOWANCE: dict[str, float] = {"free": 10.0, "plus": 50.0, "pro": 100.0}

    # Cost margin applied to LLM call costs (0.10 = 10% margin)
    COST_PER_CALL_MARGIN: float = 0.00

    # X API settings
    X_API_MARGIN: float = 0.00
    DEFAULT_X_API_COST: float = 0.001
    X_API_PRICING: dict[str, float] = {
        "TWITTER_SEARCH": 0.005,
        "TWITTER_FETCH_TWEET": 0.003,
        "TWITTER_USER_TIMELINE": 0.003,
        "TWITTER_BATCH_LOOKUP": 0.005,
        "TWITTER_CONVERSATION_COUNT": 0.001,
    }

    # Cost in USD per 1M tokens
    # Used for separate billing/usage analytics (not the credits system).
    MODEL_PRICING: dict[str, dict[str, tuple[float, float]]] = {
        "openai": {
            "gpt-5.4-272k": (2.50, 15.00),
            "gpt-5.4-272k-plus": (5.00, 22.50),
            "gpt-5.4-pro-272k": (30.00, 180.00),
            "gpt-5.4-pro-272k-plus": (60.00, 270.00),
            "gpt-5.2": (1.75, 14.00),
            "gpt-5.1": (1.25, 10.00),
            "gpt-5": (1.25, 10.00),
            "gpt-5-mini": (0.25, 2.00),
            "gpt-5-nano": (0.05, 0.40),
            "gpt-5.3-chat-latest": (1.75, 14.00),
            "gpt-5.2-chat-latest": (1.75, 14.00),
            "gpt-5.1-chat-latest": (1.25, 10.00),
            "gpt-5-chat-latest": (1.25, 10.00),
            "gpt-5.3-codex": (1.75, 14.00),
            "gpt-5.2-codex": (1.75, 14.00),
            "gpt-5.1-codex-max": (1.25, 10.00),
            "gpt-5.1-codex": (1.25, 10.00),
            "gpt-5-codex": (1.25, 10.00),
            "gpt-5.2-pro": (21.00, 168.00),
            "gpt-5-pro": (15.00, 120.00),
            "gpt-4.1": (2.00, 8.00),
            "gpt-4.1-mini": (0.40, 1.60),
            "gpt-4.1-nano": (0.10, 0.40),
            "gpt-4o": (2.50, 10.00),
            "gpt-4o-2024-05-13": (5.00, 15.00),
            "gpt-4o-mini": (0.15, 0.60),
        },
        "anthropic": {
            "claude-opus-4-6": (15.00, 75.00),
            "claude-sonnet-4-6": (3.00, 15.00),
            "claude-haiku-4-5-20251001": (0.25, 1.25),
        },
        "google": {
            "gemini-2.0-flash": (0.10, 0.40),
            "gemini-1.5-pro": (1.25, 5.00),
            "gemini-1.5-flash": (0.075, 0.30),
        },
        "moonshot": {
            "moonshot-v1-8k": (0.60, 1.80),
            "moonshot-v1-32k": (1.80, 5.40),
            "moonshot-v1-128k": (6.00, 18.00),
        },
    }

    # Fallback used when provider/model pricing is missing.
    DEFAULT_MODEL_PRICING: tuple[float, float] = (1.0, 5.0)
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "memories"
    QDRANT_CONV_COLLECTION: str = "conversation_messages"

    VIRUSTOTAL_API_KEY: str | None = None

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

    # X (Twitter) API
    X_BEARER_TOKEN: str | None = None

    # Nango (OAuth + Actions)
    NANGO_SECRET_KEY: str | None = None
    NANGO_API_BASE_URL: str = "https://api.nango.dev"
    NANGO_CONNECT_BASE_URL: str = "https://connect.nango.dev"

    # Notion via Nango
    NOTION_NANGO_INTEGRATION_ID: str | None = None

    STEEL_API_KEY: str | None = None
    STEEL_BASE_URL: str = "https://api.steel.dev"
    STEEL_SESSION_TIMEOUT: int = 900
    X_BEARER_TOKEN: str | None = None

    # Meeting bot & transcription services (optional external services)
    meeting_bot_api_url: str | None = Field(default=None, alias="MEETING_BOT_API_URL")
    transcription_api_url: str | None = Field(default=None, alias="TRANSCRIPTION_API_URL")

    # LLM used internally by the browser-use agent for vision/reasoning.
    # Defaults to the global OpenAI config. Override to use a different provider.
    BROWSER_USE_PROVIDER: str = "openai"
    BROWSER_USE_MODEL: str = "gpt-4o"
    BROWSER_TASK_TIMEOUT_SECONDS: int = 120

    MEETING_BOT_API_URL: str = "https://meeting.pags.ai"
    TRANSCRIPTION_API_URL: str | None = None

    # AWS credentials for accessing private S3 recordings
    # Not needed for pre-signed URLs (https://), only for s3:// scheme URLs.
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    AWS_REGION: str = "us-east-1"

    # Public base URL of this API server (used to build webhook callback URLs).
    # Set TUNNEL_URL for ngrok/localtunnel; otherwise set API_BASE_URL.
    API_BASE_URL: str = "http://localhost:8000"

    # Gmail Agent external service URL
    GMAIL_AGENT_API_URL: str = "http://localhost:8001"

    # Self-hosted VoIP API (Flask)
    VOIP_API_URL: str = "https://voip.pags.ai"

    # Whisper diarization stream
    WHISPER_STREAM_URL: str = "http://54.85.25.206:8008/transcribe/stream"

    # Shared secret that Whisper includes as X-Callback-Secret on async callbacks.
    # If unset, the webhook accepts callbacks without authentication (dev mode).
    TRANSCRIPTION_CALLBACK_SECRET: str | None = None
    SELF_IMPROVING_SANDBOX: bool = False

    # Execution logging persists per-LLM-call PROMPT_INPUT/LLM_OUTPUT spans to the
    # DB (and emits verbose console logs). It only feeds the internal evaluator /
    # self-improving pipeline, so it is off by default to save the per-turn DB
    # writes and noise. It turns back on automatically when the sandbox is enabled.
    EXECUTION_LOGGING_ENABLED: bool = False


settings = Settings()  # pyright: ignore[reportCallIssue]
