from fastapi import APIRouter, Request

from app.core.dependencies import AdminUser
from app.schemas.auth import (
    CajeroCreateRequest,
    CambiarEstadoOperadorResponse,
    CrearOperadorResponse,
    EstadoUsuarioRequest,
    LoginRequest,
    LoginResponse,
    MensajeResponse,
    OperadorResponse,
    ResolverSolicitudRequest,
    ResolverSolicitudResponse,
    RestablecerClaveRequest,
    SolicitudPendienteResponse,
    SolicitudRecuperacionRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Seguridad y Operadores (v1.5)"])


@router.post("/login", response_model=LoginResponse)
def login(datos: LoginRequest):
    """Autenticación dual por username o email con soporte de cambio de vista."""
    return auth_service.autenticar_usuario(
        identificador=datos.identificador,
        password=datos.password,
        modo_vista_solicitado=datos.modo_vista,
    )


@router.get("/usuarios", response_model=list[OperadorResponse])
def listar_operadores(_: AdminUser):
    """Lista todos los operadores registrados (activos e inactivos)."""
    return auth_service.listar_operadores()


@router.post("/usuarios", status_code=201, response_model=CrearOperadorResponse)
def crear_operador(nuevo: CajeroCreateRequest, request: Request, admin: AdminUser):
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


@router.patch(
    "/usuarios/{usuario_id}/estado",
    response_model=CambiarEstadoOperadorResponse,
)
def cambiar_estado_operador(
    usuario_id: int,
    datos: EstadoUsuarioRequest,
    request: Request,
    admin: AdminUser,
):
    """Baja lógica (Soft Delete) o reactivación de un operador."""
    return auth_service.cambiar_estado_operador(
        usuario_id=usuario_id,
        activo=datos.activo,
        motivo=datos.motivo,
        admin_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post(
    "/solicitar-recuperacion",
    status_code=201,
    response_model=MensajeResponse,
)
def solicitar_recuperacion_clave(datos: SolicitudRecuperacionRequest):
    """Paso 1: El operador solicita restablecer su clave; queda pendiente de aprobación Admin."""
    return auth_service.solicitar_recuperacion_clave(datos.identificador)


@router.get(
    "/solicitudes-pendientes",
    response_model=list[SolicitudPendienteResponse],
)
def listar_solicitudes_pendientes(_: AdminUser):
    """Paso 2: El Admin consulta las solicitudes de clave pendientes."""
    return auth_service.listar_solicitudes_pendientes()


@router.post(
    "/solicitudes/{solicitud_id}/resolver",
    response_model=ResolverSolicitudResponse,
    response_model_exclude_none=True,
)
def resolver_solicitud_seguridad(
    solicitud_id: int,
    decision: ResolverSolicitudRequest,
    request: Request,
    admin: AdminUser,
):
    """Paso 3: El Admin aprueba (emite token temporal de 30 min) o rechaza la solicitud."""
    return auth_service.resolver_solicitud_seguridad(
        solicitud_id=solicitud_id,
        aprobar=decision.aprobar,
        motivo_rechazo=decision.motivo_rechazo,
        admin_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post("/restablecer-clave", response_model=MensajeResponse)
def restablecer_clave_con_token(datos: RestablecerClaveRequest, request: Request):
    """Paso 4: El operador establece su nueva contraseña Argon2id usando el token aprobado."""
    return auth_service.restablecer_clave_con_token(
        token=datos.token,
        nueva_password=datos.nueva_password,
        ip_origen=request.client.host if request.client else None,
    )
