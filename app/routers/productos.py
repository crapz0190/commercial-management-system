from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.core.openapi import (
    ADMIN_RESPONSES,
    AUTH_RESPONSES,
    BAD_REQUEST_RESPONSE,
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
)
from app.schemas.productos import (
    LecturaEscaneoAdminResponse,
    LecturaEscaneoPublicResponse,
    ProductoAdminResponse,
    ProductoCreate,
    ProductoPublicResponse,
    ProductoUpdate,
)
from app.services import productos_service

router = APIRouter(
    prefix="/productos",
    tags=["Catálogo y Balanza"],
    responses=AUTH_RESPONSES,
)


def _puede_ver_costos(user: dict) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.get(
    "/escanear/{codigo}",
    response_model=LecturaEscaneoAdminResponse | LecturaEscaneoPublicResponse,
    responses=NOT_FOUND_RESPONSE,
)
def escanear_producto(
    codigo: str,
    user: CurrentUser,
    tipo_precio: Annotated[Literal["minorista", "mayorista"], Query()] = "minorista",
):
    """Escanea un EAN-13, código interno (INT-xxx), PLU o etiqueta de balanza (20/21)."""
    return productos_service.escanear_codigo(
        codigo,
        tipo_precio=tipo_precio,
        incluir_costos=_puede_ver_costos(user),
    )


@router.get("", response_model=list[ProductoAdminResponse | ProductoPublicResponse])
def listar_productos(
    user: CurrentUser,
    buscar: Annotated[str | None, Query(min_length=1)] = None,
    solo_activos: Annotated[bool, Query()] = True,
    limite: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Lista el catálogo ocultando costos y márgenes a cajeros o modo vista cajero."""
    return productos_service.listar_productos(
        buscar=buscar,
        solo_activos=solo_activos if user["rol"] == "admin" else True,
        limite=limite,
        incluir_costos=_puede_ver_costos(user),
    )


@router.get(
    "/{producto_id}",
    response_model=ProductoAdminResponse | ProductoPublicResponse,
    responses=NOT_FOUND_RESPONSE,
)
def obtener_producto(
    producto_id: Annotated[int, Path(gt=0)],
    user: CurrentUser,
):
    """Obtiene el detalle de un producto ocultando costos en vista cajero."""
    return productos_service.obtener_producto(
        producto_id,
        solo_activo=user["rol"] != "admin",
        incluir_costos=_puede_ver_costos(user),
    )


@router.post(
    "",
    response_model=ProductoAdminResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE, **CONFLICT_RESPONSE},
)
def crear_producto(datos: ProductoCreate, request: Request, admin: AdminUser):
    """Da de alta un nuevo artículo en el catálogo (solo Admin)."""
    return productos_service.crear_producto(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch(
    "/{producto_id}",
    response_model=ProductoAdminResponse,
    responses={
        **ADMIN_RESPONSES,
        **BAD_REQUEST_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
def actualizar_producto(
    producto_id: Annotated[int, Path(gt=0)],
    datos: ProductoUpdate,
    request: Request,
    admin: AdminUser,
):
    """Actualiza campos permitidos de un artículo y audita el cambio (solo Admin)."""
    return productos_service.actualizar_producto(
        producto_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )
