from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from app.core.security import decode_access_token
from app.schemas.auth import (
    CajeroCreateRequest,
    EstadoUsuarioRequest,
    LoginRequest,
    ResolverSolicitudRequest,
    RestablecerClaveRequest,
    SolicitudRecuperacionRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Seguridad y Operadores (v1.2)"])
security_scheme = HTTPBearer()


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security_scheme)],
) -> dict[str, Any]:
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado.",
        )

    user = auth_service.obtener_usuario_activo_por_id(user_id)
    user["modo_vista"] = payload.get("modo_vista", user["rol"])
    return user


def require_admin(
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    if current_user["rol"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acción restringida exclusivamente a Administradores.",
        )
    return current_user


@router.post("/login")
def login(datos: LoginRequest):
    """Autenticación dual por username o email con soporte de cambio de vista."""
    return auth_service.autenticar_usuario(
        identificador=datos.identificador,
        password=datos.password,
        modo_vista_solicitado=datos.modo_vista,
    )


@router.get("/usuarios")
def listar_operadores(admin: Annotated[dict[str, Any], Depends(require_admin)]):
    """Lista todos los operadores registrados (activos e inactivos)."""
    return auth_service.listar_operadores()


@router.post("/usuarios", status_code=201)
def crear_operador(
    nuevo: CajeroCreateRequest,
    request: Request,
    admin: Annotated[dict[str, Any], Depends(require_admin)],
):
    """Alta controlada de cajeros o nuevos administradores por un Admin."""
    return auth_service.crear_operador(
        nombre=nuevo.nombre,
        username=nuevo.username,
        email=str(nuevo.email),
        password_inicial=nuevo.password_inicial,
        rol=nuevo.rol,
        admin_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch("/usuarios/{usuario_id}/estado")
def cambiar_estado_operador(
    usuario_id: int,
    datos: EstadoUsuarioRequest,
    request: Request,
    admin: Annotated[dict[str, Any], Depends(require_admin)],
):
    """Baja lógica (Soft Delete) o reactivación de un operador."""
    return auth_service.cambiar_estado_operador(
        usuario_id=usuario_id,
        activo=datos.activo,
        motivo=datos.motivo,
        admin_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post("/solicitar-recuperacion", status_code=201)
def solicitar_recuperacion_clave(datos: SolicitudRecuperacionRequest):
    """Paso 1: El operador solicita restablecer su clave; queda pendiente de aprobación Admin."""
    return auth_service.solicitar_recuperacion_clave(datos.identificador)


@router.get("/solicitudes-pendientes")
def listar_solicitudes_pendientes(admin: Annotated[dict[str, Any], Depends(require_admin)]):
    """Paso 2: El Admin consulta las solicitudes de clave pendientes."""
    return auth_service.listar_solicitudes_pendientes()


@router.post("/solicitudes/{solicitud_id}/resolver")
def resolver_solicitud_seguridad(
    solicitud_id: int,
    decision: ResolverSolicitudRequest,
    request: Request,
    admin: Annotated[dict[str, Any], Depends(require_admin)],
):
    """Paso 3: El Admin aprueba (emite token temporal de 30 min) o rechaza la solicitud."""
    return auth_service.resolver_solicitud_seguridad(
        solicitud_id=solicitud_id,
        aprobar=decision.aprobar,
        motivo_rechazo=decision.motivo_rechazo,
        admin_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post("/restablecer-clave")
def restablecer_clave_con_token(datos: RestablecerClaveRequest, request: Request):
    """Paso 4: El operador establece su nueva contraseña Argon2id usando el token aprobado."""
    return auth_service.restablecer_clave_con_token(
        token=datos.token,
        nueva_password=datos.nueva_password,
        ip_origen=request.client.host if request.client else None,
    )
