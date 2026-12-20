from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


TipoPrecio = Literal["minorista", "mayorista"]


class ItemVentaInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    cantidad: Decimal = Field(..., gt=0, description="Unidades o kilogramos")


class PagoVentaInput(BaseModel):
    medio_pago: str = Field(..., min_length=2, max_length=20, examples=["efectivo", "debito", "transferencia"])
    monto: Decimal = Field(..., gt=0)
    referencia_posnet: str | None = Field(default=None, max_length=50)


class VentaCreate(BaseModel):
    turno_caja_id: int = Field(..., gt=0)
    cliente_id: int | None = Field(default=None, gt=0)
    tipo_precio: TipoPrecio = "minorista"
    items: list[ItemVentaInput] = Field(..., min_length=1)
    pagos: list[PagoVentaInput] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validar_fiado(self) -> "VentaCreate":
        usa_cuenta_corriente = any(p.medio_pago == "cuenta_corriente" for p in self.pagos)
        if usa_cuenta_corriente and not self.cliente_id:
            raise ValueError("Debe especificar un cliente_id para registrar pagos en cuenta_corriente.")
        return self


class LineaVentaResponse(BaseModel):
    producto_id: int
    nombre: str
    cantidad: Decimal
    precio_lista_unitario: Decimal
    precio_unitario_aplicado: Decimal
    promocion_id: int | None = None
    descuento_medio_pago_aplicado: Decimal = Decimal("0.00")
    subtotal: Decimal


class VentaResponse(BaseModel):
    id: int
    turno_caja_id: int
    usuario_id: int
    cliente_id: int | None
    tipo_precio: TipoPrecio
    total_venta: Decimal
    descuento_total_aplicado: Decimal
    estado: str
    fecha_hora: datetime
    items: list[LineaVentaResponse]

    model_config = ConfigDict(from_attributes=True)
