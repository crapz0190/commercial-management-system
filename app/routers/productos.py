from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import get_current_user, require_admin
from app.schemas.productos import (
    LecturaEscaneoResponse,
    ProductoCreate,
    ProductoResponse,
    ProductoUpdate,
)
from app.services import productos_service

router = APIRouter(prefix="/productos", tags=["Catálogo y Balanza"])

CurrentUser = Annotated[dict, Depends(get_current_user)]
AdminUser = Annotated[dict, Depends(require_admin)]


@router.get("/escanear/{codigo}", response_model=LecturaEscaneoResponse)
def escanear_producto(
    codigo: str,
    _: CurrentUser,
    tipo_precio: Literal["minorista", "mayorista"] = Query(default="minorista"),
):
    """Escanea un EAN-13, código interno (INT-xxx), PLU o etiqueta de balanza (prefijo 20/21)."""
    try:
        return productos_service.escanear_codigo(codigo, tipo_precio=tipo_precio)
    except productos_service.ProductoNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("", response_model=list[ProductoResponse])
def listar_productos(
    _: CurrentUser,
    buscar: str | None = Query(default=None, min_length=1),
    solo_activos: bool = Query(default=True),
    limite: int = Query(default=50, ge=1, le=200),
):
    return productos_service.listar_productos(
        buscar=buscar, solo_activos=solo_activos, limite=limite
    )


@router.post("", response_model=ProductoResponse, status_code=status.HTTP_201_CREATED)
def crear_producto(datos: ProductoCreate, _: AdminUser):
    try:
        return productos_service.crear_producto(datos)
    except productos_service.ProductoConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.patch("/{producto_id}", response_model=ProductoResponse)
def actualizar_producto(producto_id: int, datos: ProductoUpdate, admin: AdminUser):
    try:
        return productos_service.actualizar_producto(producto_id, datos, usuario_id=admin["id"])
    except productos_service.ProductoNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
