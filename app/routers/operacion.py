from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status

from app.core.dependencies import AdminUser
from app.core.openapi import ADMIN_RESPONSES, BAD_REQUEST_RESPONSE, NOT_FOUND_RESPONSE
from app.schemas.operacion import (
    AjustesStockListadoResponse,
    AjusteStockCreate,
    AjusteStockResponse,
    HistorialPreciosListadoResponse,
    LogsAuditoriaListadoResponse,
    MotivoAjusteStock,
)
from app.services import operacion_service

router = APIRouter(
    tags=["Inventario y Auditoría"],
    responses=ADMIN_RESPONSES,
)


@router.get(
    "/ajustes-stock",
    response_model=AjustesStockListadoResponse,
    responses=BAD_REQUEST_RESPONSE,
)
def listar_ajustes_stock(
    _: AdminUser,
    producto_id: Annotated[int | None, Query(gt=0)] = None,
    motivo: Annotated[MotivoAjusteStock | None, Query()] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return operacion_service.listar_ajustes_stock(
        producto_id=producto_id,
        motivo=motivo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/ajustes-stock",
    response_model=AjusteStockResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def registrar_ajuste_stock(datos: AjusteStockCreate, request: Request, admin: AdminUser):
    return operacion_service.registrar_ajuste_stock(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/productos/{producto_id}/historial-precios",
    response_model=HistorialPreciosListadoResponse,
    responses=NOT_FOUND_RESPONSE,
)
def listar_historial_precios(
    producto_id: Annotated[int, Path(gt=0)],
    _: AdminUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return operacion_service.listar_historial_precios(producto_id, limit=limit, offset=offset)


@router.get(
    "/auditoria",
    response_model=LogsAuditoriaListadoResponse,
    responses=BAD_REQUEST_RESPONSE,
)
def listar_logs_auditoria(
    _: AdminUser,
    usuario_id: Annotated[int | None, Query(gt=0)] = None,
    accion: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
    tabla_afectada: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return operacion_service.listar_logs_auditoria(
        usuario_id=usuario_id,
        accion=accion,
        tabla_afectada=tabla_afectada,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )
