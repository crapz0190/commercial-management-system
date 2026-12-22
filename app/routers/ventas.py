import re
from typing import Annotated

from fastapi import APIRouter, Header, Request, Response, status

from app.core.dependencies import CurrentUser
from app.core.exceptions import BusinessRuleError
from app.schemas.ventas import VentaCreate, VentaResponse
from app.services import ventas_service

router = APIRouter(prefix="/ventas", tags=["Ventas y Caja"])

_SAFE_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._-]{8,128}$")


@router.post("", response_model=VentaResponse, status_code=status.HTTP_201_CREATED)
def crear_venta(
    datos: VentaCreate,
    request: Request,
    response: Response,
    user: CurrentUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    """Registra una venta concurrente con soporte opcional de Idempotency-Key."""
    clave_limpia: str | None = None
    if idempotency_key is not None:
        clave_limpia = idempotency_key.strip()
        if not _SAFE_IDEMPOTENCY_KEY.match(clave_limpia):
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
