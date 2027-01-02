from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.core.openapi import (
    ADMIN_RESPONSES,
    AUTH_RESPONSES,
    BAD_REQUEST_RESPONSE,
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
)
from app.schemas.caja_bi import (
    AperturaCajaRequest,
    ArqueoCierreResponse,
    CierreCajaRequest,
    EstadoMovimientoCaja,
    EstadoTurnoCaja,
    MovimientoCajaAdminResponse,
    MovimientoCajaAnularRequest,
    MovimientoCajaCreate,
    MovimientoCajaPublicResponse,
    MovimientosCajaAdminListadoResponse,
    MovimientosCajaPublicListadoResponse,
    ReporteBIResponse,
    TerminalID,
    TipoMovimientoCaja,
    TurnoActualResponse,
    TurnoCajaResponse,
    TurnosCajaListadoResponse,
)
from app.services import caja_bi_service

router = APIRouter(
    tags=["Caja y Reportes BI"],
    responses=AUTH_RESPONSES,
)

SlugVistaBI = Literal[
    "resumen-financiero",
    "top-productos",
    "top-productos-30d",
    "cuentas-por-cobrar",
    "balance-mensual",
]


def _puede_ver_comisiones(user: dict[str, Any]) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.post(
    "/caja/turnos/abrir",
    response_model=TurnoCajaResponse,
    status_code=status.HTTP_201_CREATED,
    responses=CONFLICT_RESPONSE,
)
def abrir_turno_caja(datos: AperturaCajaRequest, request: Request, user: CurrentUser):
    """Abre un turno operativo en PC-1, PC-2 o PC-3."""
    return caja_bi_service.abrir_turno(
        datos,
        usuario_id=user["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/caja/turnos/actual",
    response_model=TurnoActualResponse,
    responses=NOT_FOUND_RESPONSE,
)
def obtener_turno_actual(
    user: CurrentUser,
    terminal_id: Annotated[TerminalID | None, Query()] = None,
):
    """Obtiene el turno abierto con arqueo esperado en vivo."""
    return caja_bi_service.obtener_turno_actual(
        solicitante_id=user["id"],
        es_admin=user["rol"] == "admin",
        terminal_id=terminal_id,
    )


@router.get("/caja/turnos", response_model=TurnosCajaListadoResponse)
def listar_turnos_caja(
    user: CurrentUser,
    terminal_id: Annotated[TerminalID | None, Query()] = None,
    estado: Annotated[EstadoTurnoCaja | None, Query()] = None,
    usuario_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Lista turnos paginados (cajero solo ve los propios)."""
    return caja_bi_service.listar_turnos(
        solicitante_id=user["id"],
        es_admin=user["rol"] == "admin",
        terminal_id=terminal_id,
        estado=estado,
        usuario_id=usuario_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/caja/turnos/{turno_id}/cerrar",
    response_model=ArqueoCierreResponse,
    responses={**NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def cerrar_turno_caja(
    turno_id: Annotated[int, Path(gt=0)],
    datos: CierreCajaRequest,
    request: Request,
    user: CurrentUser,
):
    """Cierra un turno y calcula el arqueo de efectivo esperado vs. declarado."""
    return caja_bi_service.cerrar_turno(
        turno_id,
        datos,
        usuario_id=user["id"],
        ip_origen=request.client.host if request.client else None,
        es_admin=user["rol"] == "admin",
    )


@router.get(
    "/caja/movimientos",
    response_model=MovimientosCajaAdminListadoResponse | MovimientosCajaPublicListadoResponse,
    responses=BAD_REQUEST_RESPONSE,
)
def listar_movimientos_caja(
    user: CurrentUser,
    turno_caja_id: Annotated[int | None, Query(gt=0)] = None,
    tipo_movimiento: Annotated[TipoMovimientoCaja | None, Query()] = None,
    estado: Annotated[EstadoMovimientoCaja | None, Query()] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Lista movimientos de caja (oculta comisiones fuera de vista admin)."""
    return caja_bi_service.listar_movimientos_caja(
        solicitante_id=user["id"],
        es_admin=user["rol"] == "admin",
        incluir_comisiones=_puede_ver_comisiones(user),
        turno_caja_id=turno_caja_id,
        tipo_movimiento=tipo_movimiento,
        estado=estado,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/caja/movimientos",
    response_model=MovimientoCajaAdminResponse | MovimientoCajaPublicResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def registrar_movimiento_caja(
    datos: MovimientoCajaCreate,
    request: Request,
    user: CurrentUser,
):
    """Registra un gasto operativo (cajero/admin) o retiro de dueño (solo admin)."""
    return caja_bi_service.registrar_movimiento_caja(
        datos,
        usuario_id=user["id"],
        es_admin=user["rol"] == "admin",
        incluir_comisiones=_puede_ver_comisiones(user),
        ip_origen=request.client.host if request.client else None,
    )


@router.post(
    "/caja/movimientos/{movimiento_id}/anular",
    response_model=MovimientoCajaAdminResponse,
    responses={**ADMIN_RESPONSES, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def anular_movimiento_caja(
    movimiento_id: Annotated[int, Path(gt=0)],
    datos: MovimientoCajaAnularRequest,
    request: Request,
    admin: AdminUser,
):
    """Anula un movimiento y revierte cuenta corriente (fiado o devolución de saldo a favor)."""
    return caja_bi_service.anular_movimiento_caja(
        movimiento_id,
        datos.motivo,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/bi/{slug_vista}",
    response_model=ReporteBIResponse,
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE},
)
def obtener_reporte_bi(
    slug_vista: SlugVistaBI,
    _: AdminUser,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
):
    """Consulta las vistas analíticas SQL del comercio (solo Admin)."""
    return caja_bi_service.consultar_vista_bi(slug_vista, limite=limite)
