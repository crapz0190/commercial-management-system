from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status

from app.core.dependencies import AdminUser
from app.core.openapi import (
    ADMIN_RESPONSES,
    BAD_REQUEST_RESPONSE,
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
)
from app.schemas.compras import (
    CompraAnularRequest,
    CompraAnularResponse,
    CompraCreate,
    CompraDetalleResponse,
    CompraResponse,
    ComprasPageResponse,
    ComprasResumenPagosResponse,
    EstadoCompra,
    EstadoPagoFiltro,
    LoteDesposteCreate,
    LoteDesposteDetalleResponse,
    LoteDesposteResponse,
    LotesDespostePageResponse,
    PagoCompraAnularRequest,
    PagoCompraAnularResponse,
    PagoCompraCreate,
    PagoCompraRegistrarResponse,
)
from app.services import compras_service

router = APIRouter(
    prefix="/compras",
    tags=["Compras y Desposte"],
    responses=ADMIN_RESPONSES,
)


@router.get("", response_model=ComprasPageResponse, responses=BAD_REQUEST_RESPONSE)
def listar_compras(
    _: AdminUser,
    proveedor_id: Annotated[int | None, Query(gt=0)] = None,
    tipo_comprobante: Annotated[str | None, Query(min_length=1, max_length=20)] = None,
    estado: Annotated[EstadoCompra | None, Query()] = None,
    estado_pago: Annotated[EstadoPagoFiltro | None, Query()] = None,
    solo_vencidas: Annotated[bool, Query()] = False,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    buscar: Annotated[str | None, Query(min_length=1, max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Lista facturas de compra paginadas con filtros operativos y de pago (solo Admin)."""
    return compras_service.listar_compras(
        proveedor_id=proveedor_id,
        tipo_comprobante=tipo_comprobante,
        estado=estado,
        estado_pago=estado_pago,
        solo_vencidas=solo_vencidas,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        buscar=buscar,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=CompraResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def crear_compra(datos: CompraCreate, request: Request, admin: AdminUser):
    """Registra una factura de proveedor (solo Admin), suma stock y actualiza precios."""
    return compras_service.registrar_compra(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/resumen-pagos",
    response_model=ComprasResumenPagosResponse,
)
def obtener_resumen_pagos(_: AdminUser):
    """Devuelve totales pendientes, parciales y vencidos de compras activas (solo Admin)."""
    return compras_service.obtener_resumen_pagos_compras()


@router.get("/desposte", response_model=LotesDespostePageResponse, responses=BAD_REQUEST_RESPONSE)
def listar_lotes_desposte(
    _: AdminUser,
    compra_id: Annotated[int | None, Query(gt=0)] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Lista lotes de desposte paginados (solo Admin)."""
    return compras_service.listar_lotes_desposte(
        compra_id=compra_id,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/desposte",
    response_model=LoteDesposteResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def crear_lote_desposte(datos: LoteDesposteCreate, request: Request, admin: AdminUser):
    """Registra un desposte de media res (solo Admin) con margen sobre venta (HU-06)."""
    return compras_service.registrar_lote_desposte(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/desposte/{lote_id}",
    response_model=LoteDesposteDetalleResponse,
    responses=NOT_FOUND_RESPONSE,
)
def obtener_lote_desposte(
    lote_id: Annotated[int, Path(gt=0)],
    _: AdminUser,
):
    """Obtiene el detalle de un lote de desposte con todos sus cortes (solo Admin)."""
    return compras_service.obtener_lote_desposte_detalle(lote_id)


@router.get(
    "/{compra_id}",
    response_model=CompraDetalleResponse,
    responses=NOT_FOUND_RESPONSE,
)
def obtener_compra(
    compra_id: Annotated[int, Path(gt=0)],
    _: AdminUser,
):
    """Obtiene el detalle fiscal, los ítems y el historial de pagos de una compra (solo Admin)."""
    return compras_service.obtener_compra_detalle(compra_id)


@router.post(
    "/{compra_id}/anular",
    response_model=CompraAnularResponse,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def anular_compra(
    compra_id: Annotated[int, Path(gt=0)],
    datos: CompraAnularRequest,
    request: Request,
    admin: AdminUser,
):
    """Anula una compra activa sin despostes ni pagos activos (solo Admin)."""
    return compras_service.anular_compra(
        compra_id,
        datos.motivo,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post(
    "/{compra_id}/pagos",
    response_model=PagoCompraRegistrarResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def registrar_pago_compra(
    compra_id: Annotated[int, Path(gt=0)],
    datos: PagoCompraCreate,
    request: Request,
    admin: AdminUser,
):
    """Registra un pago total o parcial sobre una compra activa (solo Admin)."""
    return compras_service.registrar_pago_compra(
        compra_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post(
    "/{compra_id}/pagos/{pago_id}/anular",
    response_model=PagoCompraAnularResponse,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def anular_pago_compra(
    compra_id: Annotated[int, Path(gt=0)],
    pago_id: Annotated[int, Path(gt=0)],
    datos: PagoCompraAnularRequest,
    request: Request,
    admin: AdminUser,
):
    """Anula lógicamente un pago registrado en una compra (solo Admin)."""
    return compras_service.anular_pago_compra(
        compra_id,
        pago_id,
        datos.motivo,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )
