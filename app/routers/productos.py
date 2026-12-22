from typing import Literal

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.schemas.productos import (
    LecturaEscaneoAdminResponse,
    LecturaEscaneoPublicResponse,
    ProductoAdminResponse,
    ProductoCreate,
    ProductoPublicResponse,
    ProductoUpdate,
)
from app.services import productos_service

router = APIRouter(prefix="/productos", tags=["Catálogo y Balanza"])


def _puede_ver_costos(user: dict) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.get(
    "/escanear/{codigo}",
    response_model=LecturaEscaneoAdminResponse | LecturaEscaneoPublicResponse,
)
def escanear_producto(
    codigo: str,
    user: CurrentUser,
    tipo_precio: Literal["minorista", "mayorista"] = Query(default="minorista"),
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
    buscar: str | None = Query(default=None, min_length=1),
    solo_activos: bool = Query(default=True),
    limite: int = Query(default=50, ge=1, le=200),
):
    """Lista el catálogo ocultando costos y márgenes a cajeros o modo vista cajero."""
    return productos_service.listar_productos(
        buscar=buscar,
        solo_activos=solo_activos if user["rol"] == "admin" else True,
        limite=limite,
        incluir_costos=_puede_ver_costos(user),
    )


@router.post("", response_model=ProductoAdminResponse, status_code=status.HTTP_201_CREATED)
def crear_producto(datos: ProductoCreate, request: Request, admin: AdminUser):
    """Da de alta un nuevo artículo en el catálogo (solo Admin)."""
    return productos_service.crear_producto(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch("/{producto_id}", response_model=ProductoAdminResponse)
def actualizar_producto(
    producto_id: int,
    datos: ProductoUpdate,
    request: Request,
    admin: AdminUser,
):
    """Actualiza precio, costo o estado de un artículo y audita el cambio (solo Admin)."""
    return productos_service.actualizar_producto(
        producto_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )
