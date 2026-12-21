from fastapi import APIRouter, Request, status

from app.core.dependencies import CurrentUser
from app.schemas.ventas import VentaCreate, VentaResponse
from app.services import ventas_service

router = APIRouter(prefix="/ventas", tags=["Ventas y Caja"])


@router.post("", response_model=VentaResponse, status_code=status.HTTP_201_CREATED)
def crear_venta(datos: VentaCreate, request: Request, user: CurrentUser):
    """Registra una venta concurrente aplicando promos o descuento por medio de pago."""
    return ventas_service.registrar_venta(
        datos,
        usuario_id=user["id"],
        ip_origen=request.client.host if request.client else None,
    )
