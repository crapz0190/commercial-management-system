from functools import lru_cache
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "gestion_comercial_db"
    db_user: str = "postgres"
    db_password: SecretStr = SecretStr("")
    app_env: str = "development"
    rounding_multiple: int = 50
    jwt_secret_key: SecretStr = SecretStr("dev_secret_key_cambiar_en_produccion_2026")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validar_seguridad_produccion(self) -> "Settings":
        if (
            self.app_env == "production"
            and self.jwt_secret_key.get_secret_value() == "dev_secret_key_cambiar_en_produccion_2026"
        ):
            raise ValueError("JWT_SECRET_KEY no puede usar el valor por defecto en producción.")
        return self

    @property
    def database_url(self) -> str:
        password = self.db_password.get_secret_value()
        return (
            f"postgresql://{self.db_user}:{password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
