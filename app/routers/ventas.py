import re
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Path, Query, Request, Response, status

from app.core.dependencies import AdminUser, CurrentUser
from app.core.exceptions import BusinessRuleError
from app.core.openapi import (
    ADMIN_RESPONSES,
    AUTH_RESPONSES,
    BAD_REQUEST_RESPONSE,
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
)
from app.schemas.ventas import (
    EstadoVenta,
    VentaAnularRequest,
    VentaAnularResponse,
    VentaCotizacionResponse,
    VentaCotizarRequest,
    VentaCreate,
    VentaDetalleAdminResponse,
    VentaDetallePublicResponse,
    VentaResponse,
    VentasPageResponse,
)
from app.services import ventas_service

router = APIRouter(
    prefix="/ventas",
    tags=["Ventas y Caja"],
    responses=AUTH_RESPONSES,
)

_SAFE_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._-]{8,128}$")


def _puede_ver_costos(user: dict[str, Any]) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.get("", response_model=VentasPageResponse, responses=BAD_REQUEST_RESPONSE)
def listar_ventas(
    user: CurrentUser,
    turno_caja_id: Annotated[int | None, Query(gt=0)] = None,
    usuario_id: Annotated[int | None, Query(gt=0)] = None,
    cliente_id: Annotated[int | None, Query(gt=0)] = None,
    terminal_id: Annotated[str | None, Query(min_length=2, max_length=20)] = None,
    tipo_precio: Annotated[Literal["minorista", "mayorista"] | None, Query()] = None,
    estado: Annotated[EstadoVenta | None, Query()] = None,
    medio_pago: Annotated[str | None, Query(min_length=2, max_length=20)] = None,
    fecha_desde: Annotated[date | None, Query()] = None,
    fecha_hasta: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Lista ventas paginadas (cajero solo accede a sus propias operaciones)."""
    return ventas_service.listar_ventas(
        solicitante_id=user["id"],
        es_admin=user["rol"] == "admin",
        turno_caja_id=turno_caja_id,
        usuario_id=usuario_id,
        cliente_id=cliente_id,
        terminal_id=terminal_id,
        tipo_precio=tipo_precio,
        estado=estado,
        medio_pago=medio_pago,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{venta_id}",
    response_model=VentaDetalleAdminResponse | VentaDetallePublicResponse,
    responses=NOT_FOUND_RESPONSE,
)
def obtener_venta(
    venta_id: Annotated[int, Path(gt=0)],
    user: CurrentUser,
):
    """Obtiene cabecera, ítems y pagos de una venta (oculta costos y comisiones en vista cajero)."""
    return ventas_service.obtener_venta_detalle(
        venta_id,
        solicitante_id=user["id"],
        es_admin=user["rol"] == "admin",
        incluir_costos=_puede_ver_costos(user),
    )


@router.post(
    "",
    response_model=VentaResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {
            "headers": {
                "X-Idempotent-Replay": {
                    "description": (
                        "Presente con valor 'true' cuando la respuesta proviene de un "
                        "reintento idempotente ya registrado."
                    ),
                    "schema": {"type": "string", "enum": ["true"]},
                }
            }
        },
        **BAD_REQUEST_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
def crear_venta(
    datos: VentaCreate,
    request: Request,
    response: Response,
    user: CurrentUser,
    idempotency_key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            description=(
                "Clave opcional de idempotencia por usuario "
                "(8 a 128 caracteres [A-Za-z0-9._-])."
            ),
            examples=["venta-pc1-20261227-0001"],
        ),
    ] = None,
):
    """Registra una venta concurrente con soporte opcional de Idempotency-Key."""
    clave_limpia: str | None = None
    if idempotency_key is not None:
        clave_limpia = idempotency_key.strip()
        if not _SAFE_IDEMPOTENCY_KEY.fullmatch(clave_limpia):
            raise BusinessRuleError(
                "Idempotency-Key inválida: usa entre 8 y 128 caracteres [A-Za-z0-9._-].",
                code="INVALID_IDEMPOTENCY_KEY",
            )

    resultado, replayed = ventas_service.registrar_venta(
        datos,
        usuario_id=user["id"],
        ip_origen=request.client.host if request.client else None,
        idempotency_key=clave_limpia,
        es_admin=user["rol"] == "admin",
    )
    if replayed:
        response.headers["X-Idempotent-Replay"] = "true"
    return resultado


@router.post(
    "/cotizar",
    response_model=VentaCotizacionResponse,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def cotizar_venta(
    datos: VentaCotizarRequest,
    _user: CurrentUser,
):
    """Cotiza ítems, promociones y descuentos por medio de pago sin modificar stock."""
    return ventas_service.cotizar_venta(datos)


@router.post(
    "/{venta_id}/anular",
    response_model=VentaAnularResponse,
    responses={**ADMIN_RESPONSES, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def anular_venta(
    venta_id: Annotated[int, Path(gt=0)],
    datos: VentaAnularRequest,
    request: Request,
    admin: AdminUser,
):
    """Anula una venta completada, revierte el stock y deja registro de auditoría (solo Admin)."""
    return ventas_service.anular_venta(
        venta_id,
        datos.motivo,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )
