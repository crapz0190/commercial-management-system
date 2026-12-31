from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TipoUnidad = Literal["unidad", "kg", "litro"]
OrigenMargen = Literal["producto", "marca", "categoria"]
ALICUOTAS_IVA_VALIDAS = (Decimal("0.00"), Decimal("10.50"), Decimal("21.00"))
_CAMPOS_NO_NULABLES_UPDATE = frozenset(
    {
        "nombre",
        "categoria_id",
        "alicuota_iva",
        "precio_minorista",
        "costo_unitario_actual",
        "stock_minimo",
        "auto_actualizar_precio",
        "aplica_descuento_medio_pago",
        "activo",
    }
)


def _normalizar_identificador_opcional(v: object) -> object:
    if isinstance(v, str):
        limpio = v.strip()
        return limpio or None
    return v


class ProductoBase(BaseModel):
    codigo_barras: str | None = Field(default=None, max_length=50, examples=["7790001000011"])
    plu_balanza: str | None = Field(default=None, max_length=10, examples=["0101"])
    nombre: str = Field(..., min_length=2, max_length=150)
    categoria_id: int = Field(..., gt=0)
    proveedor_id: int | None = Field(default=None, gt=0)
    tipo_unidad: TipoUnidad
    costo_unitario_actual: Decimal = Field(default=Decimal("0.00"), ge=0)
    alicuota_iva: Decimal = Field(default=Decimal("21.00"))
    margen_objetivo_pct: Decimal | None = Field(
        default=None,
        gt=Decimal("-100"),
        lt=Decimal("100"),
        description="Si es null, hereda el margen_default_pct de su categoría.",
    )
    auto_actualizar_precio: bool = True
    precio_minorista: Decimal = Field(..., ge=0)
    precio_mayorista: Decimal | None = Field(default=None, ge=0)
    stock_actual: Decimal = Field(default=Decimal("0.000"), ge=0)
    stock_minimo: Decimal = Field(default=Decimal("0.000"), ge=0)
    aplica_descuento_medio_pago: bool = True

    @field_validator("codigo_barras", "plu_balanza", mode="before")
    @classmethod
    def limpiar_identificadores(cls, v: object) -> object:
        return _normalizar_identificador_opcional(v)

    @field_validator("nombre")
    @classmethod
    def limpiar_nombre(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre debe tener al menos 2 caracteres.")
        return limpio

    @model_validator(mode="after")
    def validar_reglas_producto(self) -> "ProductoBase":
        if not self.codigo_barras and not self.plu_balanza:
            raise ValueError("El producto debe tener al menos un codigo_barras o un plu_balanza.")
        if self.alicuota_iva not in ALICUOTAS_IVA_VALIDAS:
            raise ValueError("La alícuota de IVA debe ser 0.00, 10.50 o 21.00.")
        return self


class ProductoCreate(ProductoBase):
    pass


class ProductoUpdate(BaseModel):
    codigo_barras: str | None = Field(default=None, max_length=50, examples=["7790001000011"])
    plu_balanza: str | None = Field(default=None, max_length=10, examples=["0101"])
    nombre: str | None = Field(default=None, min_length=2, max_length=150)
    categoria_id: int | None = Field(default=None, gt=0)
    proveedor_id: int | None = Field(default=None, gt=0)
    alicuota_iva: Decimal | None = None
    margen_objetivo_pct: Decimal | None = Field(
        default=None,
        gt=Decimal("-100"),
        lt=Decimal("100"),
        description="Enviar null para limpiar el override y heredar de la categoría.",
    )
    auto_actualizar_precio: bool | None = None
    precio_minorista: Decimal | None = Field(default=None, ge=0)
    precio_mayorista: Decimal | None = Field(default=None, ge=0)
    costo_unitario_actual: Decimal | None = Field(default=None, ge=0)
    stock_minimo: Decimal | None = Field(default=None, ge=0)
    aplica_descuento_medio_pago: bool | None = None
    activo: bool | None = None
    motivo_cambio: str | None = Field(default="Ajuste manual desde catálogo", max_length=100)

    @field_validator("codigo_barras", "plu_balanza", mode="before")
    @classmethod
    def limpiar_identificadores(cls, v: object) -> object:
        return _normalizar_identificador_opcional(v)

    @field_validator("nombre")
    @classmethod
    def limpiar_nombre(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre debe tener al menos 2 caracteres.")
        return limpio

    @model_validator(mode="after")
    def validar_campos_update(self) -> "ProductoUpdate":
        enviados = self.model_fields_set
        for campo in _CAMPOS_NO_NULABLES_UPDATE:
            if campo in enviados and getattr(self, campo) is None:
                raise ValueError(f"El campo '{campo}' no puede ser null.")
        if "alicuota_iva" in enviados and self.alicuota_iva not in ALICUOTAS_IVA_VALIDAS:
            raise ValueError("La alícuota de IVA debe ser 0.00, 10.50 o 21.00.")
        return self


class ProductoPublicResponse(BaseModel):
    id: int
    codigo_barras: str | None = None
    plu_balanza: str | None = None
    nombre: str
    categoria_id: int
    proveedor_id: int | None = None
    tipo_unidad: TipoUnidad
    alicuota_iva: Decimal
    precio_minorista: Decimal
    precio_mayorista: Decimal | None = None
    stock_actual: Decimal
    stock_minimo: Decimal
    aplica_descuento_medio_pago: bool
    activo: bool
    actualizado_en: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductoAdminResponse(ProductoPublicResponse):
    costo_unitario_actual: Decimal
    margen_objetivo_pct: Decimal | None = None
    auto_actualizar_precio: bool
    categoria_margen_default_pct: Decimal
    margen_efectivo_pct: Decimal
    origen_margen: OrigenMargen
    recargo_equivalente_pct: Decimal


class _LecturaEscaneoBase(BaseModel):
    origen: Literal["ean13_o_interno", "balanza_peso", "balanza_importe"]
    codigo_leido: str
    cantidad_detectada: Decimal = Field(default=Decimal("1.000"))
    subtotal_estimado: Decimal


class LecturaEscaneoPublicResponse(_LecturaEscaneoBase):
    producto: ProductoPublicResponse


class LecturaEscaneoAdminResponse(_LecturaEscaneoBase):
    producto: ProductoAdminResponse
