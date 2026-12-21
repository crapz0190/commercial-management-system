from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user
from app.schemas.ventas import VentaCreate, VentaResponse
from app.services import ventas_service

router = APIRouter(prefix="/ventas", tags=["Ventas y Caja"])

CurrentUser = Annotated[dict, Depends(get_current_user)]


@router.post("", response_model=VentaResponse, status_code=status.HTTP_201_CREATED)
def crear_venta(datos: VentaCreate, user: CurrentUser):
    """Registra una venta concurrente aplicando promos o descuento por medio de pago."""
    try:
        return ventas_service.registrar_venta(datos, usuario_id=user["id"])
    except ventas_service.VentaNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ventas_service.VentaValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
