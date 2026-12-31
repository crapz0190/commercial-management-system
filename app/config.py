from functools import lru_cache
from typing import Literal

from psycopg.conninfo import make_conninfo
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "staging", "production"]
JwtAlgorithm = Literal["HS256", "HS384", "HS512"]

_DEFAULT_DEV_JWT_SECRET = "dev_secret_key_cambiar_en_produccion_2026"  # noqa: S105
_PLACEHOLDER_JWT_SECRETS = frozenset(
    {
        _DEFAULT_DEV_JWT_SECRET,
        "cambiar_por_clave_hexadecimal_generada_con_secrets_token_hex_32",
    }
)


class Settings(BaseSettings):
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "gestion_comercial_db"
    db_user: str = "postgres"
    db_password: SecretStr = SecretStr("")
    db_pool_min_size: int = Field(default=2, ge=1)
    db_pool_max_size: int = Field(default=10, ge=1)
    db_pool_timeout: float = Field(default=10.0, gt=0)
    db_connect_timeout: int = Field(default=5, ge=1)
    db_lock_timeout_ms: int = Field(default=5000, ge=100)
    db_statement_timeout_ms: int = Field(default=15000, ge=1000)

    app_env: AppEnv = "development"
    rounding_multiple: int = Field(default=50, ge=1)
    auto_price_allow_decrease: bool = False
    balanza_importe_en_centavos: bool = False
    cors_origins: list[str] = Field(default_factory=list)

    jwt_secret_key: SecretStr = SecretStr(_DEFAULT_DEV_JWT_SECRET)
    jwt_algorithm: JwtAlgorithm = "HS256"
    jwt_expire_minutes: int = Field(default=30, ge=5, le=480)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("cors_origins")
    @classmethod
    def normalizar_cors_origins(cls, v: list[str]) -> list[str]:
        return [limpio for origin in v if (limpio := origin.strip().rstrip("/"))]

    @model_validator(mode="after")
    def validar_configuracion(self) -> "Settings":
        if self.db_pool_max_size < self.db_pool_min_size:
            raise ValueError("DB_POOL_MAX_SIZE debe ser mayor o igual que DB_POOL_MIN_SIZE.")
        if self.app_env in ("staging", "production"):
            db_pass = self.db_password.get_secret_value().strip()
            if not db_pass or db_pass.lower() == "cambiar_esta_clave":
                raise ValueError(
                    "DB_PASSWORD no puede estar vacío ni usar el valor de ejemplo "
                    "en staging/production."
                )
            secreto = self.jwt_secret_key.get_secret_value().strip()
            if (
                secreto in _PLACEHOLDER_JWT_SECRETS
                or secreto.lower().startswith(("cambiar_", "change_me", "dev_secret"))
                or len(secreto) < 32
            ):
                raise ValueError(
                    "JWT_SECRET_KEY debe tener al menos 32 caracteres aleatorios "
                    "y no puede usar un valor de ejemplo o por defecto en staging/production."
                )
            if "*" in self.cors_origins:
                raise ValueError(
                    "CORS_ORIGINS no puede incluir '*' en staging/production."
                )
        return self

    @property
    def database_url(self) -> str:
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=self.db_name,
            user=self.db_user,
            password=self.db_password.get_secret_value(),
            connect_timeout=self.db_connect_timeout,
            options=(
                f"-c lock_timeout={self.db_lock_timeout_ms} "
                f"-c statement_timeout={self.db_statement_timeout_ms}"
            ),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
