from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    identificador: str = Field(..., description="Username (ej. caja1) o Email")
    password: str
    modo_vista: str | None = Field(
        None,
        pattern="^(admin|cajero)$",
        description="Permite a un admin operar en modo vista cajero",
    )


class CajeroCreateRequest(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=100)
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password_inicial: str = Field(..., min_length=6)
    rol: str = Field(default="cajero", pattern="^(admin|cajero)$")


class EstadoUsuarioRequest(BaseModel):
    activo: bool
    motivo: str = Field(..., min_length=3, max_length=200)


class SolicitudRecuperacionRequest(BaseModel):
    identificador: str


class ResolverSolicitudRequest(BaseModel):
    aprobar: bool
    motivo_rechazo: str | None = None


class RestablecerClaveRequest(BaseModel):
    token: str
    nueva_password: str = Field(..., min_length=6)
