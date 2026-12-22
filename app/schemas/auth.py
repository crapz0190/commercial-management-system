import re
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

RolUsuario = Literal["admin", "cajero"]


class LoginRequest(BaseModel):
    identificador: str = Field(..., min_length=1, max_length=150, description="Username o Email")
    password: str = Field(..., min_length=1, max_length=128)
    modo_vista: RolUsuario | None = Field(
        default=None,
        description="Permite a un admin operar en modo vista cajero",
    )

    @field_validator("identificador")
    @classmethod
    def limpiar_identificador(cls, v: str) -> str:
        limpio = v.strip()
        if not limpio:
            raise ValueError("El identificador no puede estar vacío.")
        return limpio


class CajeroCreateRequest(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=100)
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password_inicial: str = Field(..., min_length=8, max_length=128)
    rol: RolUsuario = "cajero"

    @field_validator("nombre")
    @classmethod
    def limpiar_nombre(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre debe tener al menos 2 caracteres.")
        return limpio

    @field_validator("username")
    @classmethod
    def validar_username(cls, v: str) -> str:
        limpio = v.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,50}", limpio):
            raise ValueError(
                "El username debe usar 3-50 caracteres [A-Za-z0-9._-]."
            )
        return limpio


class EstadoUsuarioRequest(BaseModel):
    activo: bool
    motivo: str = Field(..., min_length=3, max_length=200)


class SolicitudRecuperacionRequest(BaseModel):
    identificador: str = Field(..., min_length=1, max_length=150)

    @field_validator("identificador")
    @classmethod
    def limpiar_identificador(cls, v: str) -> str:
        return v.strip()


class ResolverSolicitudRequest(BaseModel):
    aprobar: bool
    motivo_rechazo: str | None = Field(default=None, max_length=200)


class RestablecerClaveRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    nueva_password: str = Field(..., min_length=8, max_length=128)
