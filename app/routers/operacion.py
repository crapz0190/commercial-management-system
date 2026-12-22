from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import AdminUser
from app.schemas.operacion import (
    AjustesStockListadoResponse,
    AjusteStockCreate,
    AjusteStockResponse,
    HistorialPreciosListadoResponse,
    LogsAuditoriaListadoResponse,
    MotivoAjusteStock,
)
from app.services import operacion_service

router = APIRouter(tags=["Inventario y Auditoría"])


@router.get("/ajustes-stock", response_model=AjustesStockListadoResponse)
def listar_ajustes_stock(
    _: AdminUser,
    producto_id: int | None = Query(default=None, gt=0),
    motivo: Annotated[MotivoAjusteStock | None, Query()] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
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
)
def listar_historial_precios(
    producto_id: int,
    _: AdminUser,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return operacion_service.listar_historial_precios(producto_id, limit=limit, offset=offset)


@router.get("/auditoria", response_model=LogsAuditoriaListadoResponse)
def listar_logs_auditoria(
    _: AdminUser,
    usuario_id: int | None = Query(default=None, gt=0),
    accion: str | None = Query(default=None, min_length=1, max_length=50),
    tabla_afectada: str | None = Query(default=None, min_length=1, max_length=50),
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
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
