from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.schemas.clientes import (
    AbonoClienteCreate,
    AbonoClienteResponse,
    ClienteCreate,
    ClienteListadoResponse,
    ClienteResponse,
    ClienteUpdate,
    MovimientosCuentaListadoResponse,
    NivelConfianza,
)
from app.services import clientes_service

router = APIRouter(prefix="/clientes", tags=["Clientes y Cuenta Corriente"])


@router.get("", response_model=ClienteListadoResponse)
def listar_clientes(
    user: CurrentUser,
    buscar: str | None = Query(default=None, min_length=1),
    nivel_confianza: Annotated[NivelConfianza | None, Query()] = None,
    con_deuda: bool | None = Query(default=None),
    solo_activos: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return clientes_service.listar_clientes(
        buscar=buscar,
        nivel_confianza=nivel_confianza,
        con_deuda=con_deuda,
        solo_activos=solo_activos if user["rol"] == "admin" else True,
        limit=limit,
        offset=offset,
    )


@router.get("/{cliente_id}", response_model=ClienteResponse)
def obtener_cliente(cliente_id: int, _: CurrentUser):
    return clientes_service.obtener_cliente(cliente_id)


@router.post("", response_model=ClienteResponse, status_code=status.HTTP_201_CREATED)
def crear_cliente(datos: ClienteCreate, request: Request, admin: AdminUser):
    return clientes_service.crear_cliente(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch("/{cliente_id}", response_model=ClienteResponse)
def actualizar_cliente(
    cliente_id: int,
    datos: ClienteUpdate,
    request: Request,
    admin: AdminUser,
):
    return clientes_service.actualizar_cliente(
        cliente_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get("/{cliente_id}/movimientos", response_model=MovimientosCuentaListadoResponse)
def listar_movimientos_cliente(
    cliente_id: int,
    _: CurrentUser,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return clientes_service.listar_movimientos_cliente(cliente_id, limit=limit, offset=offset)


@router.post(
    "/{cliente_id}/abonos",
    response_model=AbonoClienteResponse,
    status_code=status.HTTP_201_CREATED,
)
def registrar_abono_cliente(
    cliente_id: int,
    datos: AbonoClienteCreate,
    request: Request,
    user: CurrentUser,
):
    return clientes_service.registrar_abono_cliente(
        cliente_id,
        datos,
        usuario_id=user["id"],
        es_admin=user["rol"] == "admin",
        ip_origen=request.client.host if request.client else None,
    )
