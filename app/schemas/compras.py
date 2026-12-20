from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


TipoComprobante = Literal["A", "B", "C", "X"]


class ItemCompraInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    cantidad: Decimal = Field(..., gt=0)
    costo_unitario_facturado: Decimal = Field(..., ge=0)


class CompraCreate(BaseModel):
    proveedor_id: int = Field(..., gt=0)
    tipo_comprobante: TipoComprobante
    numero_comprobante: str = Field(..., min_length=1, max_length=40)
    fecha_compra: date = Field(default_factory=date.today)
    subtotal_neto: Decimal = Field(..., ge=0)
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0)
    percepciones_iva_iibb: Decimal = Field(default=Decimal("0.00"), ge=0)
    impuestos_internos: Decimal = Field(default=Decimal("0.00"), ge=0)
    total_factura: Decimal = Field(..., ge=0)
    actualizar_precios_venta: bool = True
    items: list[ItemCompraInput] = Field(..., min_length=1)


class CompraResponse(BaseModel):
    id: int
    proveedor_id: int
    usuario_id: int
    tipo_comprobante: TipoComprobante
    numero_comprobante: str
    fecha_compra: date
    total_factura: Decimal
    estado: str
    creado_en: datetime

    model_config = ConfigDict(from_attributes=True)


class CorteDesposteInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    peso_obtenido_kg: Decimal = Field(..., gt=0)
    cantidad_piezas: int = Field(default=0, ge=0)
    margen_aplicado_pct: Decimal = Field(..., description="Permite negativos (ej. -5.00 en picada)")
    precio_venta_kg_confirmado: Decimal | None = Field(
        default=None, ge=0, description="Si se omite, se usa el precio sugerido redondeado"
    )


class LoteDesposteCreate(BaseModel):
    compra_id: int | None = Field(default=None, gt=0)
    fecha_desposte: date = Field(default_factory=date.today)
    peso_bruto_factura_kg: Decimal = Field(..., gt=0)
    costo_total_lote: Decimal = Field(..., gt=0)
    cortes: list[CorteDesposteInput] = Field(..., min_length=1)


class DetalleDesposteResponse(BaseModel):
    producto_id: int
    peso_obtenido_kg: Decimal
    margen_aplicado_pct: Decimal
    precio_venta_kg_sugerido: Decimal
    precio_venta_kg_confirmado: Decimal


class LoteDesposteResponse(BaseModel):
    id: int
    compra_id: int | None
    fecha_desposte: date
    peso_bruto_factura_kg: Decimal
    peso_limpio_vendible_kg: Decimal
    merma_kg: Decimal
    costo_real_kg_limpio: Decimal
    cortes: list[DetalleDesposteResponse]
