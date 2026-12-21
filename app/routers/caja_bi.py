from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import get_current_user, require_admin
from app.schemas.caja_bi import (
    AperturaCajaRequest,
    ArqueoCierreResponse,
    CierreCajaRequest,
    ReporteBIResponse,
    TurnoCajaResponse,
)
from app.services import caja_bi_service

router = APIRouter(tags=["Caja y Reportes BI"])

CurrentUser = Annotated[dict, Depends(get_current_user)]
AdminUser = Annotated[dict, Depends(require_admin)]

SlugVistaBI = Literal[
    "resumen-financiero",
    "top-productos",
    "cuentas-por-cobrar",
    "balance-mensual",
]


@router.post(
    "/caja/turnos/abrir", response_model=TurnoCajaResponse, status_code=status.HTTP_201_CREATED
)
def abrir_turno_caja(datos: AperturaCajaRequest, user: CurrentUser):
    """Abre un turno operativo en PC-1, PC-2 o PC-3."""
    try:
        return caja_bi_service.abrir_turno(datos, usuario_id=user["id"])
    except caja_bi_service.CajaConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/caja/turnos/{turno_id}/cerrar", response_model=ArqueoCierreResponse)
def cerrar_turno_caja(turno_id: int, datos: CierreCajaRequest, _: CurrentUser):
    """Cierra un turno y calcula el arqueo de efectivo esperado vs. declarado."""
    try:
        return caja_bi_service.cerrar_turno(turno_id, datos)
    except caja_bi_service.CajaNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except caja_bi_service.CajaConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/bi/{slug_vista}", response_model=ReporteBIResponse)
def obtener_reporte_bi(
    slug_vista: SlugVistaBI,
    _: AdminUser,
    limite: int = Query(default=100, ge=1, le=500),
):
    """Consulta las vistas analíticas SQL del comercio (solo Admin)."""
    return caja_bi_service.consultar_vista_bi(slug_vista, limite=limite)
