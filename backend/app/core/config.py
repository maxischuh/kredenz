from pathlib import Path
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _setting(name: str) -> AliasChoices:
    """Installations set up before the rename to Kredenz still use the MISE_ names."""
    return AliasChoices('KREDENZ_' + name, 'MISE_' + name)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="POSTGRES_", extra="ignore")

    host: str = "localhost"
    port: int = Field(default=5432, ge=1, le=65535)
    db: str = "mise"
    user: str = "mise"
    password: SecretStr = SecretStr("")

    allowed_origins: list[str] = Field(
        default=['http://127.0.0.1:5173', 'http://127.0.0.1:8080'],
        validation_alias=_setting('ALLOWED_ORIGINS'),
    )
    cookie_secure: bool = Field(default=True, validation_alias=_setting('COOKIE_SECURE'))
    session_hours: int = Field(default=8760, ge=1, le=8760, validation_alias=_setting('SESSION_HOURS'))

    data_dir: Path = Field(default=Path(__file__).resolve().parents[3] / 'data', validation_alias=_setting('DATA_DIR'))
    max_upload_bytes: int = Field(default=500*1024*1024, ge=1, validation_alias=_setting('MAX_UPLOAD_BYTES'))
    max_expanded_bytes: int = Field(default=500*1024*1024, ge=1, validation_alias=_setting('MAX_EXPANDED_BYTES'))
    max_import_entries: int = Field(default=2000, ge=1, validation_alias=_setting('MAX_IMPORT_ENTRIES'))
    max_entry_bytes: int = Field(default=20*1024*1024, ge=1, validation_alias=_setting('MAX_ENTRY_BYTES'))
    max_image_pixels: int = Field(default=20_000_000, ge=1, validation_alias=_setting('MAX_IMAGE_PIXELS'))

    max_json_bytes: int = Field(default=1024*1024, ge=1, validation_alias=_setting('MAX_JSON_BYTES'))

    # The container image sets this to the built interface. Unset, only the API is served and Vite does the rest.
    web_dir: Path | None = Field(default=None, validation_alias='KREDENZ_WEB_DIR')

    # Compose sets this only where the optional updater runs.
    updater_url: str = Field(default='', validation_alias='KREDENZ_UPDATER_URL')
    releases_url: str = Field(default='https://api.github.com/repos/maxischuh/kredenz/releases', validation_alias='KREDENZ_RELEASES')
