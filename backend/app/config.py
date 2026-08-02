from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://courtsense:courtsense@localhost:5432/courtsense"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Clerk authentication
    CLERK_SECRET_KEY: str = ""

    # OpenAI
    OPENAI_API_KEY: str = ""

    # AWS
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    S3_BUCKET: str = "courtsense-videos"
    AWS_REGION: str = "us-east-1"

    # Stripe
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    # Public frontend URL — used for Stripe success/cancel and portal return URLs
    FRONTEND_URL: str = "http://localhost:3000"

    # Application
    ENVIRONMENT: str = "development"
    CORS_ORIGINS: str = "http://localhost:3000"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
