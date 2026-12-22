from typing import Any

from fastapi import APIRouter, Query, Request, status

from app.core.dependencies import AdminUser, CurrentUser
from app.schemas.catalogo_extra import (
    CategoriaCreate,
    CategoriaResponse,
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

router = APIRouter(tags=["Catálogo, Promociones y Medios de Pago"])


def _puede_ver_comisiones(user: dict[str, Any]) -> bool:
    return bool(user["rol"] == "admin" and user["modo_vista"] == "admin")


@router.get("/categorias", response_model=list[CategoriaResponse])
def listar_categorias(_: CurrentUser):
    return catalogo_extra_service.listar_categorias()


@router.post(
    "/categorias",
    response_model=CategoriaResponse,
    status_code=status.HTTP_201_CREATED,
)
def crear_categoria(datos: CategoriaCreate, request: Request, admin: AdminUser):
    return catalogo_extra_service.crear_categoria(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch("/categorias/{categoria_id}", response_model=CategoriaResponse)
def actualizar_categoria(
    categoria_id: int,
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


@router.get("/proveedores", response_model=list[ProveedorResponse])
def listar_proveedores(
    _: AdminUser,
    buscar: str | None = Query(default=None, min_length=1),
    solo_activos: bool = Query(default=True),
):
    return catalogo_extra_service.listar_proveedores(buscar=buscar, solo_activos=solo_activos)


@router.post(
    "/proveedores",
    response_model=ProveedorResponse,
    status_code=status.HTTP_201_CREATED,
)
def crear_proveedor(datos: ProveedorCreate, request: Request, admin: AdminUser):
    return catalogo_extra_service.crear_proveedor(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch("/proveedores/{proveedor_id}", response_model=ProveedorResponse)
def actualizar_proveedor(
    proveedor_id: int,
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
    solo_activos: bool = Query(default=True),
):
    return catalogo_extra_service.listar_medios_pago(
        solo_activos=solo_activos if user["rol"] == "admin" else True,
        incluir_comisiones=_puede_ver_comisiones(user),
    )


@router.patch("/medios-pago/{medio_pago}", response_model=MedioPagoAdminResponse)
def actualizar_medio_pago(
    medio_pago: str,
    datos: MedioPagoUpdate,
    request: Request,
    admin: AdminUser,
):
    return catalogo_extra_service.actualizar_medio_pago(
        medio_pago,
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.get("/promociones", response_model=list[PromocionResponse])
def listar_promociones(
    user: CurrentUser,
    solo_activas: bool = Query(default=True),
    vigentes_ahora: bool = Query(default=False),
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
)
def crear_promocion(datos: PromocionCreate, request: Request, admin: AdminUser):
    return catalogo_extra_service.crear_promocion(
        datos,
        usuario_id=admin["id"],
        ip_origen=request.client.host if request.client else None,
    )


@router.patch("/promociones/{promocion_id}", response_model=PromocionResponse)
def actualizar_promocion(
    promocion_id: int,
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
