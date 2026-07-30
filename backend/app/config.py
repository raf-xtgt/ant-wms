from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

# pydantic-settings parses .env into this Settings object but does not export it
# to os.environ. google-genai (used by ADK for Vertex AI) reads
# GOOGLE_GENAI_USE_VERTEXAI / GOOGLE_CLOUD_PROJECT / GOOGLE_CLOUD_LOCATION /
# GOOGLE_APPLICATION_CREDENTIALS directly from os.environ, so it needs this too.
load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    app_name: str = "Ant WMS Backend"
    app_version: str = "0.1.0"
    debug: bool = False

    # JWT & Auth
    secret_key: str = "dev-secret-key-should-be-changed-in-production-1234567890"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 10080  # 7 days

    # Supabase Configuration
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_storage_bucket: str = Field(default="inventory-uploads", alias="SUPABASE_STORAGE_BUCKET")

    # Direct DB Connections
    database_url: str = Field(..., alias="DATABASE_URL")
    database_url_pooler: str = Field(..., alias="DATABASE_URL_POOLER")

    # DataHub config
    datahub_gms_url: str = Field(default="http://localhost:8080", alias="DATAHUB_GMS_URL")
    datahub_pat: str = Field(default="", alias="DATAHUB_PAT")

    # CORS Settings
    allowed_origins: list[str] = ["*"]
    allowed_methods: list[str] = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    allowed_headers: list[str] = ["*"]
    allow_credentials: bool = False

    @property
    def async_database_url(self) -> str:
        """Converts postgresql:// to postgresql+asyncpg:// for asyncpg driver."""
        url = self.database_url_pooler or self.database_url
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def async_direct_database_url(self) -> str:
        """Converts direct database_url to postgresql+asyncpg:// for migrations/ddl."""
        url = self.database_url
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def sync_database_url(self) -> str:
        """Returns the sync connection URL (e.g. for migrations)."""
        return self.database_url

settings = Settings()
