from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.schemas.caja_bi import (
    AperturaCajaRequest,
    ArqueoCierreResponse,
    CierreCajaRequest,
    EstadoMovimientoCaja,
    MovimientoCajaAnularRequest,
    MovimientoCajaCreate,
    MovimientoCajaResponse,
    MovimientosCajaListadoResponse,
    ReporteBIResponse,
    TerminalID,
    TurnoActualResponse,
    TurnoCajaResponse,
    TurnosCajaListadoResponse,
)
from app.services import caja_bi_service

router = APIRouter(tags=["Caja y Reportes BI"])

SlugVistaBI = Literal[
    "resumen-financiero",
    "top-productos",
    "top-productos-30d",
    "cuentas-por-cobrar",
    "balance-mensual",
]
TipoMovimientoFiltro = Literal["gasto_operativo", "retiro_dueno", "cobro_fiado"]


@router.post(
    "/caja/turnos/abrir",
    response_model=TurnoCajaResponse,
    status_code=status.HTTP_201_CREATED,
)
def abrir_turno_caja(datos: AperturaCajaRequest, request: Request, user: CurrentUser):
    """Abre un turno operativo en PC-1, PC-2 o PC-3."""
    return caja_bi_service.abrir_turno(
        datos,
        usuario_id=user["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get("/caja/turnos/actual", response_model=TurnoActualResponse)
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
    estado: Literal["abierta", "cerrada"] | None = Query(default=None),
    usuario_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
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


@router.post("/caja/turnos/{turno_id}/cerrar", response_model=ArqueoCierreResponse)
def cerrar_turno_caja(
    turno_id: int,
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


@router.get("/caja/movimientos", response_model=MovimientosCajaListadoResponse)
def listar_movimientos_caja(
    user: CurrentUser,
    turno_caja_id: int | None = Query(default=None, gt=0),
    tipo_movimiento: Annotated[TipoMovimientoFiltro | None, Query()] = None,
    estado: Annotated[EstadoMovimientoCaja | None, Query()] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """Lista movimientos de caja (gastos, retiros y cobros de fiado)."""
    return caja_bi_service.listar_movimientos_caja(
        solicitante_id=user["id"],
        es_admin=user["rol"] == "admin",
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
    response_model=MovimientoCajaResponse,
    status_code=status.HTTP_201_CREATED,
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
        ip_origen=request.client.host if request.client else None,
    )


@router.post(
    "/caja/movimientos/{movimiento_id}/anular",
    response_model=MovimientoCajaResponse,
)
def anular_movimiento_caja(
    movimiento_id: int,
    datos: MovimientoCajaAnularRequest,
    request: Request,
    admin: AdminUser,
):
    """Anula un movimiento de caja y revierte cuenta corriente si era cobro de fiado."""
    return caja_bi_service.anular_movimiento_caja(
        movimiento_id,
        datos.motivo,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get("/bi/{slug_vista}", response_model=ReporteBIResponse)
def obtener_reporte_bi(
    slug_vista: SlugVistaBI,
    _: AdminUser,
    limite: int = Query(default=100, ge=1, le=500),
):
    """Consulta las vistas analíticas SQL del comercio (solo Admin)."""
    return caja_bi_service.consultar_vista_bi(slug_vista, limite=limite)
