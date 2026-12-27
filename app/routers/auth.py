from typing import Annotated

from fastapi import APIRouter, Path, Request

from app.core.dependencies import AdminUser, CurrentUser
from app.core.openapi import (
    ADMIN_RESPONSES,
    AUTH_RESPONSES,
    BAD_REQUEST_RESPONSE,
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
    problem_response,
)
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
    UsuarioSesionResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Seguridad y Operadores"])


@router.post(
    "/login",
    response_model=LoginResponse,
    responses={401: problem_response("Credenciales inválidas o cuenta desactivada.")},
)
def login(datos: LoginRequest):
    """Autenticación dual por username o email con soporte de cambio de vista."""
    return auth_service.autenticar_usuario(
        identificador=datos.identificador,
        password=datos.password,
        modo_vista_solicitado=datos.modo_vista,
    )


@router.get("/me", response_model=UsuarioSesionResponse, responses=AUTH_RESPONSES)
def obtener_sesion_actual(current_user: CurrentUser):
    """Devuelve la sesión activa del operador autenticado (rol_real y modo_vista)."""
    return {
        "id": current_user["id"],
        "nombre": current_user["nombre"],
        "username": current_user["username"],
        "rol_real": current_user["rol"],
        "modo_vista": current_user["modo_vista"],
    }


@router.get("/usuarios", response_model=list[OperadorResponse], responses=ADMIN_RESPONSES)
def listar_operadores(_: AdminUser):
    """Lista todos los operadores registrados (activos e inactivos)."""
    return auth_service.listar_operadores()


@router.post(
    "/usuarios",
    status_code=201,
    response_model=CrearOperadorResponse,
    responses={**ADMIN_RESPONSES, **CONFLICT_RESPONSE},
)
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
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def cambiar_estado_operador(
    usuario_id: Annotated[int, Path(gt=0)],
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
    responses=ADMIN_RESPONSES,
)
def listar_solicitudes_pendientes(_: AdminUser):
    """Paso 2: El Admin consulta las solicitudes de clave pendientes."""
    return auth_service.listar_solicitudes_pendientes()


@router.post(
    "/solicitudes/{solicitud_id}/resolver",
    response_model=ResolverSolicitudResponse,
    response_model_exclude_none=True,
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def resolver_solicitud_seguridad(
    solicitud_id: Annotated[int, Path(gt=0)],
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


@router.post(
    "/restablecer-clave",
    response_model=MensajeResponse,
    responses=BAD_REQUEST_RESPONSE,
)
def restablecer_clave_con_token(datos: RestablecerClaveRequest, request: Request):
    """Paso 4: El operador establece su nueva contraseña Argon2id usando el token aprobado."""
    return auth_service.restablecer_clave_con_token(
        token=datos.token,
        nueva_password=datos.nueva_password,
        ip_origen=request.client.host if request.client else None,
    )
