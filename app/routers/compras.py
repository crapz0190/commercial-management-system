from fastapi import APIRouter, Request, status

from app.core.dependencies import AdminUser
from app.schemas.compras import (
    CompraCreate,
    CompraResponse,
    LoteDesposteCreate,
    LoteDesposteResponse,
)
from app.services import compras_service

router = APIRouter(prefix="/compras", tags=["Compras y Desposte"])


@router.post("", response_model=CompraResponse, status_code=status.HTTP_201_CREATED)
def crear_compra(datos: CompraCreate, request: Request, admin: AdminUser):
    """Registra una factura de proveedor (solo Admin), suma stock y actualiza precios."""
    return compras_service.registrar_compra(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.post("/desposte", response_model=LoteDesposteResponse, status_code=status.HTTP_201_CREATED)
def crear_lote_desposte(datos: LoteDesposteCreate, request: Request, admin: AdminUser):
    """Registra un desposte de media res (solo Admin) con margen sobre venta (HU-06)."""
    return compras_service.registrar_lote_desposte(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )
