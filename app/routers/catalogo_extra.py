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
from app.schemas.catalogo_extra import (
    CategoriaAdminResponse,
    CategoriaCreate,
    CategoriaPublicResponse,
    CategoriaUpdate,
    MedioPagoAdminResponse,
    MedioPagoPublicResponse,
    MedioPagoUpdate,
    PromocionCreate,
    PromocionResponse,
    PromocionUpdate,
    ProveedorCreate,
    ProveedorResponse,
    ProveedorUpdate,
)
from app.services import catalogo_extra_service

router = APIRouter(
    tags=["Catálogo, Promociones y Medios de Pago"],
    responses=AUTH_RESPONSES,
)


def _es_vista_admin(user: dict[str, Any]) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.get(
    "/categorias",
    response_model=list[CategoriaAdminResponse | CategoriaPublicResponse],
)
def listar_categorias(user: CurrentUser):
    """Lista categorías ocultando margen_default_pct fuera de rol/modo admin."""
    return catalogo_extra_service.listar_categorias(
        incluir_margenes=_es_vista_admin(user),
    )


@router.post(
    "/categorias",
    response_model=CategoriaAdminResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**ADMIN_RESPONSES, **CONFLICT_RESPONSE},
)
def crear_categoria(datos: CategoriaCreate, request: Request, admin: AdminUser):
    return catalogo_extra_service.crear_categoria(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch(
    "/categorias/{categoria_id}",
    response_model=CategoriaAdminResponse,
    responses={**ADMIN_RESPONSES, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def actualizar_categoria(
    categoria_id: Annotated[int, Path(gt=0)],
    datos: CategoriaUpdate,
    request: Request,
    admin: AdminUser,
):
    return catalogo_extra_service.actualizar_categoria(
        categoria_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/proveedores",
    response_model=list[ProveedorResponse],
    responses=ADMIN_RESPONSES,
)
def listar_proveedores(
    _: AdminUser,
    buscar: Annotated[str | None, Query(min_length=1)] = None,
    solo_activos: Annotated[bool, Query()] = True,
):
    return catalogo_extra_service.listar_proveedores(buscar=buscar, solo_activos=solo_activos)


@router.post(
    "/proveedores",
    response_model=ProveedorResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**ADMIN_RESPONSES, **CONFLICT_RESPONSE},
)
def crear_proveedor(datos: ProveedorCreate, request: Request, admin: AdminUser):
    return catalogo_extra_service.crear_proveedor(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch(
    "/proveedores/{proveedor_id}",
    response_model=ProveedorResponse,
    responses={**ADMIN_RESPONSES, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE},
)
def actualizar_proveedor(
    proveedor_id: Annotated[int, Path(gt=0)],
    datos: ProveedorUpdate,
    request: Request,
    admin: AdminUser,
):
    return catalogo_extra_service.actualizar_proveedor(
        proveedor_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get(
    "/medios-pago",
    response_model=list[MedioPagoAdminResponse | MedioPagoPublicResponse],
)
def listar_medios_pago(
    user: CurrentUser,
    solo_activos: Annotated[bool, Query()] = True,
):
    return catalogo_extra_service.listar_medios_pago(
        solo_activos=solo_activos if user["rol"] == "admin" else True,
        incluir_comisiones=_es_vista_admin(user),
    )


@router.patch(
    "/medios-pago/{medio_pago}",
    response_model=MedioPagoAdminResponse,
    responses={**ADMIN_RESPONSES, **NOT_FOUND_RESPONSE},
)
def actualizar_medio_pago(
    medio_pago: Annotated[
        str,
        Path(
            pattern=r"^[A-Za-z0-9_]{2,20}$",
            description=(
                "Clave natural (slug) del medio de pago en config_medios_pago "
                "(no es un ID numérico). Consultar los valores vigentes en GET /medios-pago; "
                "el servicio normaliza a minúsculas antes de buscar."
            ),
            examples=["efectivo"],
        ),
    ],
    datos: MedioPagoUpdate,
    request: Request,
    admin: AdminUser,
):
    """Actualiza configuración comercial y bancaria de un medio de pago por slug (solo Admin)."""
    return catalogo_extra_service.actualizar_medio_pago(
        medio_pago,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get("/promociones", response_model=list[PromocionResponse])
def listar_promociones(
    user: CurrentUser,
    solo_activas: Annotated[bool, Query()] = True,
    vigentes_ahora: Annotated[bool, Query()] = False,
):
    es_admin = user["rol"] == "admin"
    return catalogo_extra_service.listar_promociones(
        solo_activas=solo_activas if es_admin else True,
        vigentes_ahora=vigentes_ahora if es_admin else True,
    )


@router.post(
    "/promociones",
    response_model=PromocionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def crear_promocion(datos: PromocionCreate, request: Request, admin: AdminUser):
    return catalogo_extra_service.crear_promocion(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch(
    "/promociones/{promocion_id}",
    response_model=PromocionResponse,
    responses={**ADMIN_RESPONSES, **BAD_REQUEST_RESPONSE, **NOT_FOUND_RESPONSE},
)
def actualizar_promocion(
    promocion_id: Annotated[int, Path(gt=0)],
    datos: PromocionUpdate,
    request: Request,
    admin: AdminUser,
):
    return catalogo_extra_service.actualizar_promocion(
        promocion_id,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )
