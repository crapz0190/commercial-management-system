from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.core.openapi import (
    ADMIN_RESPONSES,
    AUTH_RESPONSES,
    BAD_REQUEST_RESPONSE,
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
)
from app.schemas.clientes import (
    AbonoClienteAdminResponse,
    AbonoClienteCreate,
    AbonoClientePublicResponse,
    ClienteCreate,
    ClienteListadoResponse,
    ClienteResponse,
    ClienteUpdate,
    DevolucionSaldoFavorCreate,
    DevolucionSaldoFavorResponse,
    MovimientosCuentaListadoResponse,
    NivelConfianza,
)
from app.services import clientes_service

router = APIRouter(
    prefix="/clientes",
    tags=["Clientes y Cuenta Corriente"],
    responses=AUTH_RESPONSES,
)


def _puede_ver_comisiones(user: dict[str, Any]) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.get("", response_model=ClienteListadoResponse)
def listar_clientes(
    user: CurrentUser,
    buscar: Annotated[str | None, Query(min_length=1)] = None,
    nivel_confianza: Annotated[NivelConfianza | None, Query()] = None,
    con_deuda: Annotated[bool | None, Query()] = None,
    solo_activos: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return clientes_service.listar_clientes(
        buscar=buscar,
        nivel_confianza=nivel_confianza,
        con_deuda=con_deuda,
        solo_activos=solo_activos if user["rol"] == "admin" else True,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{cliente_id}",
    response_model=ClienteResponse,
    responses=NOT_FOUND_RESPONSE,
)
def obtener_cliente(
    cliente_id: Annotated[int, Path(gt=0)],
    _: CurrentUser,
):
    return clientes_service.obtener_cliente(cliente_id)


@router.post(
    "",
    response_model=ClienteResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**ADMIN_RESPONSES, **CONFLICT_RESPONSE},
)
def crear_cliente(datos: ClienteCreate, request: Request, admin: AdminUser):
    return clientes_service.crear_cliente(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch(
    "/{cliente_id}",
    response_model=ClienteResponse,
    responses={**ADMIN_RESPONSES, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def actualizar_cliente(
    cliente_id: Annotated[int, Path(gt=0)],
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


@router.post(
    "/{cliente_id}/devoluciones-saldo-favor",
    response_model=DevolucionSaldoFavorResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def registrar_devolucion_saldo_favor(
    cliente_id: Annotated[int, Path(gt=0)],
    datos: DevolucionSaldoFavorCreate,
    request: Request,
    admin: AdminUser,
):
    return clientes_service.registrar_devolucion_saldo_favor(
        cliente_id,
        datos,
        usuario_id=admin["id"],
        es_admin=True,
        ip_origen=request.client.host if request.client else None,
    )
    

@router.get(
    "/{cliente_id}/movimientos",
    response_model=MovimientosCuentaListadoResponse,
    responses=NOT_FOUND_RESPONSE,
)
def listar_movimientos_cliente(
    cliente_id: Annotated[int, Path(gt=0)],
    _: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return clientes_service.listar_movimientos_cliente(cliente_id, limit=limit, offset=offset)


@router.post(
    "/{cliente_id}/abonos",
    response_model=AbonoClienteAdminResponse | AbonoClientePublicResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def registrar_abono_cliente(
    cliente_id: Annotated[int, Path(gt=0)],
    datos: AbonoClienteCreate,
    request: Request,
    user: CurrentUser,
):
    return clientes_service.registrar_abono_cliente(
        cliente_id,
        datos,
        usuario_id=user["id"],
        es_admin=user["rol"] == "admin",
        incluir_comisiones=_puede_ver_comisiones(user),
        ip_origen=request.client.host if request.client else None,
    )
