from typing import Literal

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.schemas.caja_bi import (
    AperturaCajaRequest,
    ArqueoCierreResponse,
    CierreCajaRequest,
    ReporteBIResponse,
    TurnoCajaResponse,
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


@router.get("/bi/{slug_vista}", response_model=ReporteBIResponse)
def obtener_reporte_bi(
    slug_vista: SlugVistaBI,
    _: AdminUser,
    limite: int = Query(default=100, ge=1, le=500),
):
    """Consulta las vistas analíticas SQL del comercio (solo Admin)."""
    return caja_bi_service.consultar_vista_bi(slug_vista, limite=limite)
