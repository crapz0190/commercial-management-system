import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TipoPromoSoportado = Literal["cantidad_mismo_producto", "descuento_porcentaje"]
TipoPromo = Literal["cantidad_mismo_producto", "combo_productos", "descuento_porcentaje"]
AplicaTipoPrecio = Literal["minorista", "mayorista", "ambos"]
_SAFE_MEDIO_PAGO = re.compile(r"^[a-z0-9_]{2,20}$")


def _normalizar_medios_pago(valores: list[str]) -> list[str]:
    normalizados: list[str] = []
    vistos: set[str] = set()
    for raw in valores:
        limpio = raw.strip().lower()
        if not _SAFE_MEDIO_PAGO.fullmatch(limpio):
            raise ValueError(
                f"El medio de pago '{raw}' debe usar 2-20 caracteres en minúscula [a-z0-9_]."
            )
        if limpio in vistos:
            raise ValueError(f"El medio de pago '{limpio}' está repetido.")
        vistos.add(limpio)
        normalizados.append(limpio)
    return sorted(normalizados)

def _limpiar_opcional(valor: str | None) -> str | None:
    if valor is None:
        return None
    limpio = valor.strip()
    return limpio or None


def _rechazar_nulos(modelo: BaseModel, campos_no_nulos: tuple[str, ...]) -> None:
    for campo in campos_no_nulos:
        if campo in modelo.model_fields_set and getattr(modelo, campo) is None:
            raise ValueError(f"El campo '{campo}' no puede ser nulo.")


class CategoriaCreate(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=80)
    margen_default_pct: Decimal = Field(default=Decimal("30.00"), gt=-100, lt=100)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre de la categoría debe tener al menos 2 caracteres.")
        return limpio


class CategoriaUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=80)
    margen_default_pct: Decimal | None = Field(default=None, gt=-100, lt=100)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre de la categoría debe tener al menos 2 caracteres.")
        return limpio

    @model_validator(mode="after")
    def validar_update(self) -> "CategoriaUpdate":
        if not self.model_fields_set:
            raise ValueError("Debés enviar al menos un campo para actualizar.")
        _rechazar_nulos(self, ("nombre", "margen_default_pct"))
        return self


class CategoriaPublicResponse(BaseModel):
    id: int
    nombre: str

    model_config = ConfigDict(from_attributes=True)


class CategoriaAdminResponse(CategoriaPublicResponse):
    margen_default_pct: Decimal


class ProveedorCreate(BaseModel):
    razon_social: str = Field(..., min_length=2, max_length=120)
    cuit: str | None = Field(default=None, max_length=20)
    telefono: str | None = Field(default=None, max_length=30)

    @field_validator("razon_social")
    @classmethod
    def validar_razon(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("La razón social debe tener al menos 2 caracteres.")
        return limpio

    @field_validator("cuit", "telefono")
    @classmethod
    def normalizar_opcionales(cls, v: str | None) -> str | None:
        return _limpiar_opcional(v)


class ProveedorUpdate(BaseModel):
    razon_social: str | None = Field(default=None, min_length=2, max_length=120)
    cuit: str | None = Field(default=None, max_length=20)
    telefono: str | None = Field(default=None, max_length=30)
    activo: bool | None = None

    @field_validator("razon_social")
    @classmethod
    def validar_razon(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("La razón social debe tener al menos 2 caracteres.")
        return limpio

    @field_validator("cuit", "telefono")
    @classmethod
    def normalizar_opcionales(cls, v: str | None) -> str | None:
        return _limpiar_opcional(v)

    @model_validator(mode="after")
    def validar_update(self) -> "ProveedorUpdate":
        if not self.model_fields_set:
            raise ValueError("Debés enviar al menos un campo para actualizar.")
        _rechazar_nulos(self, ("razon_social", "activo"))
        return self


class ProveedorResponse(BaseModel):
    id: int
    razon_social: str
    cuit: str | None = None
    telefono: str | None = None
    activo: bool

    model_config = ConfigDict(from_attributes=True)


class MedioPagoPublicResponse(BaseModel):
    medio_pago: str
    descripcion: str
    porcentaje_descuento: Decimal
    permite_promociones: bool
    activo: bool

    model_config = ConfigDict(from_attributes=True)


class MedioPagoAdminResponse(MedioPagoPublicResponse):
    comision_bancaria_pct: Decimal
    dias_acreditacion: int


class MedioPagoUpdate(BaseModel):
    descripcion: str | None = Field(default=None, min_length=2, max_length=60)
    comision_bancaria_pct: Decimal | None = Field(default=None, ge=0, le=100)
    porcentaje_descuento: Decimal | None = Field(default=None, ge=0, le=100)
    dias_acreditacion: int | None = Field(default=None, ge=0, le=180)
    permite_promociones: bool | None = None
    activo: bool | None = None

    @field_validator("descripcion")
    @classmethod
    def validar_descripcion(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("La descripción debe tener al menos 2 caracteres.")
        return limpio

    @model_validator(mode="after")
    def validar_update(self) -> "MedioPagoUpdate":
        if not self.model_fields_set:
            raise ValueError("Debés enviar al menos un campo para actualizar.")
        _rechazar_nulos(
            self,
            (
                "descripcion",
                "comision_bancaria_pct",
                "porcentaje_descuento",
                "dias_acreditacion",
                "permite_promociones",
                "activo",
            ),
        )
        return self


class DetallePromocionInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    cantidad_requerida: Decimal = Field(..., gt=0, max_digits=10, decimal_places=3)


class DetallePromocionResponse(BaseModel):
    id: int
    producto_id: int
    producto_nombre: str
    cantidad_requerida: Decimal

    model_config = ConfigDict(from_attributes=True)


class PromocionCreate(BaseModel):
    nombre: str = Field(..., min_length=3, max_length=120)
    tipo_promo: TipoPromoSoportado
    precio_promocional_total: Decimal | None = Field(default=None, gt=0)
    descuento_porcentaje: Decimal | None = Field(default=None, gt=0, le=100)
    aplica_tipo_precio: AplicaTipoPrecio = "minorista"
    medios_pago: list[str] = Field(..., min_length=1)
    solo_efectivo_transferencia: bool = Field(
        default=True,
        description="Deprecado: usar medios_pago. Se conserva por compatibilidad.",
    )
    fecha_inicio: datetime | None = None
    fecha_fin: datetime | None = None
    activa: bool = True
    detalles: list[DetallePromocionInput] = Field(..., min_length=1)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 3:
            raise ValueError("El nombre de la promoción debe tener al menos 3 caracteres.")
        return limpio

    @field_validator("medios_pago")
    @classmethod
    def validar_medios_pago(cls, v: list[str]) -> list[str]:
        return _normalizar_medios_pago(v)

    @model_validator(mode="after")
    def validar_reglas_promo(self) -> "PromocionCreate":
        ids = [d.producto_id for d in self.detalles]
        if len(ids) != len(set(ids)):
            raise ValueError("No se puede repetir el mismo producto en una promoción.")

        if self.tipo_promo == "cantidad_mismo_producto":
            if self.precio_promocional_total is None or self.descuento_porcentaje is not None:
                raise ValueError(
                    "cantidad_mismo_producto exige precio_promocional_total "
                    "y descuento_porcentaje nulo."
                )
            if len(self.detalles) != 1:
                raise ValueError("cantidad_mismo_producto debe incluir exactamente 1 producto.")
        else:
            if self.descuento_porcentaje is None or self.precio_promocional_total is not None:
                raise ValueError(
                    "descuento_porcentaje exige descuento_porcentaje "
                    "y precio_promocional_total nulo."
                )

        if self.fecha_inicio and self.fecha_fin and self.fecha_fin <= self.fecha_inicio:
            raise ValueError("fecha_fin debe ser posterior a fecha_inicio.")
        return self


class PromocionUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=3, max_length=120)
    precio_promocional_total: Decimal | None = Field(default=None, gt=0)
    descuento_porcentaje: Decimal | None = Field(default=None, gt=0, le=100)
    aplica_tipo_precio: AplicaTipoPrecio | None = None
    medios_pago: list[str] | None = Field(default=None, min_length=1)
    solo_efectivo_transferencia: bool | None = Field(
        default=None,
        description="Deprecado: usar medios_pago. Se conserva por compatibilidad.",
    )
    fecha_inicio: datetime | None = None
    fecha_fin: datetime | None = None
    activa: bool | None = None
    detalles: list[DetallePromocionInput] | None = Field(default=None, min_length=1)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        if len(limpio) < 3:
            raise ValueError("El nombre de la promoción debe tener al menos 3 caracteres.")
        return limpio

    @field_validator("medios_pago")
    @classmethod
    def validar_medios_pago(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _normalizar_medios_pago(v)

    @model_validator(mode="after")
    def validar_update(self) -> "PromocionUpdate":
        if not self.model_fields_set:
            raise ValueError("Debés enviar al menos un campo para actualizar.")
        _rechazar_nulos(
            self,
            (
                "nombre",
                "aplica_tipo_precio",
                "medios_pago",
                "solo_efectivo_transferencia",
                "fecha_inicio",
                "activa",
                "detalles",
            ),
        )
        if self.detalles is not None:
            ids = [d.producto_id for d in self.detalles]
            if len(ids) != len(set(ids)):
                raise ValueError("No se puede repetir el mismo producto en una promoción.")
        if (
            self.fecha_inicio is not None
            and self.fecha_fin is not None
            and self.fecha_fin <= self.fecha_inicio
        ):
            raise ValueError("fecha_fin debe ser posterior a fecha_inicio.")

        return self


class PromocionResponse(BaseModel):
    id: int
    nombre: str
    tipo_promo: TipoPromo
    precio_promocional_total: Decimal | None = None
    descuento_porcentaje: Decimal | None = None
    aplica_tipo_precio: AplicaTipoPrecio
    medios_pago: list[str]
    solo_efectivo_transferencia: bool
    fecha_inicio: datetime
    fecha_fin: datetime | None = None
    activa: bool
    detalles: list[DetallePromocionResponse]

    model_config = ConfigDict(from_attributes=True)
