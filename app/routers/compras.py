from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import require_admin
from app.schemas.compras import (
    CompraCreate,
    CompraResponse,
    LoteDesposteCreate,
    LoteDesposteResponse,
)
from app.services import compras_service

router = APIRouter(prefix="/compras", tags=["Compras y Desposte"])

AdminUser = Annotated[dict, Depends(require_admin)]


@router.post("", response_model=CompraResponse, status_code=status.HTTP_201_CREATED)
def crear_compra(datos: CompraCreate, admin: AdminUser):
    """Registra una factura de proveedor (solo Admin), suma stock y actualiza precios."""
    try:
        return compras_service.registrar_compra(datos, usuario_id=admin["id"])
    except compras_service.CompraNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/desposte", response_model=LoteDesposteResponse, status_code=status.HTTP_201_CREATED)
def crear_lote_desposte(datos: LoteDesposteCreate, admin: AdminUser):
    """Registra un desposte de media res (solo Admin), calcula merma y actualiza cortes."""
    try:
        return compras_service.registrar_lote_desposte(datos, usuario_id=admin["id"])
    except compras_service.CompraNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except compras_service.CompraValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
