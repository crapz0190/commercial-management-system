from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TipoUnidad = Literal["unidad", "kg", "litro"]
ALICUOTAS_IVA_VALIDAS = (Decimal("0.00"), Decimal("10.50"), Decimal("21.00"))


class ProductoBase(BaseModel):
    codigo_barras: str | None = Field(default=None, max_length=50, examples=["7790001000011"])
    plu_balanza: str | None = Field(default=None, max_length=10, examples=["0101"])
    nombre: str = Field(..., min_length=2, max_length=150)
    categoria_id: int = Field(..., gt=0)
    proveedor_id: int | None = Field(default=None, gt=0)
    tipo_unidad: TipoUnidad
    costo_unitario_actual: Decimal = Field(default=Decimal("0.00"), ge=0)
    alicuota_iva: Decimal = Field(default=Decimal("21.00"))
    margen_objetivo_pct: Decimal = Field(
        default=Decimal("30.00"),
        gt=Decimal("-100"),
        lt=Decimal("100"),
    )
    precio_minorista: Decimal = Field(..., ge=0)
    precio_mayorista: Decimal | None = Field(default=None, ge=0)
    stock_actual: Decimal = Field(default=Decimal("0.000"), ge=0)
    stock_minimo: Decimal = Field(default=Decimal("0.000"), ge=0)
    aplica_descuento_medio_pago: bool = True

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
    nombre: str | None = Field(default=None, min_length=2, max_length=150)
    precio_minorista: Decimal | None = Field(default=None, ge=0)
    precio_mayorista: Decimal | None = Field(default=None, ge=0)
    costo_unitario_actual: Decimal | None = Field(default=None, ge=0)
    stock_minimo: Decimal | None = Field(default=None, ge=0)
    aplica_descuento_medio_pago: bool | None = None
    activo: bool | None = None
    motivo_cambio: str | None = Field(default="Ajuste manual desde catálogo", max_length=100)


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
    margen_objetivo_pct: Decimal


class _LecturaEscaneoBase(BaseModel):
    origen: Literal["ean13_o_interno", "balanza_peso", "balanza_importe"]
    codigo_leido: str
    cantidad_detectada: Decimal = Field(default=Decimal("1.000"))
    subtotal_estimado: Decimal


class LecturaEscaneoPublicResponse(_LecturaEscaneoBase):
    producto: ProductoPublicResponse


class LecturaEscaneoAdminResponse(_LecturaEscaneoBase):
    producto: ProductoAdminResponse
