import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TipoPrecio = Literal["minorista", "mayorista"]
_SAFE_MEDIO_PAGO = re.compile(r"^[a-z0-9_]{2,20}$")


class ItemVentaInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    cantidad: Decimal = Field(..., gt=0, description="Unidades o kilogramos")


class PagoVentaInput(BaseModel):
    medio_pago: str = Field(
        ...,
        min_length=2,
        max_length=20,
        examples=["efectivo", "debito", "transferencia"],
    )
    monto: Decimal = Field(..., gt=0)
    referencia_posnet: str | None = Field(default=None, max_length=50)

    @field_validator("medio_pago")
    @classmethod
    def normalizar_medio_pago(cls, v: str) -> str:
        limpio = v.strip().lower()
        if not _SAFE_MEDIO_PAGO.fullmatch(limpio):
            raise ValueError(
                "El medio_pago debe usar 2-20 caracteres en minúscula [a-z0-9_]."
            )
        return limpio


class VentaCreate(BaseModel):
    turno_caja_id: int = Field(..., gt=0)
    cliente_id: int | None = Field(default=None, gt=0)
    tipo_precio: TipoPrecio = "minorista"
    items: list[ItemVentaInput] = Field(..., min_length=1)
    pagos: list[PagoVentaInput] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validar_cuenta_cliente(self) -> "VentaCreate":
        usa_cuenta = any(
            p.medio_pago in ("cuenta_corriente", "saldo_a_favor") for p in self.pagos
        )
        if usa_cuenta and not self.cliente_id:
            raise ValueError(
                "Debe especificar cliente_id para pagos con cuenta_corriente o saldo_a_favor."
            )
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

EstadoVenta = Literal["completada", "anulada"]


class VentaResumenResponse(BaseModel):
    id: int
    turno_caja_id: int
    terminal_id: str
    usuario_id: int
    usuario_username: str
    cliente_id: int | None = None
    cliente_nombre: str | None = None
    fecha_hora: datetime
    tipo_precio: Literal["minorista", "mayorista"]
    total_venta: Decimal
    descuento_total_aplicado: Decimal
    cantidad_items: int
    medios_pago: list[str]
    estado: EstadoVenta


class VentasPageResponse(BaseModel):
    items: list[VentaResumenResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class PagoVentaDetallePublicResponse(BaseModel):
    id: int
    medio_pago: str
    monto: Decimal
    descuento_aplicado: Decimal
    referencia_posnet: str | None = None


class PagoVentaDetalleAdminResponse(PagoVentaDetallePublicResponse):
    comision_pct_aplicada: Decimal


class LineaVentaDetallePublicResponse(BaseModel):
    id: int
    producto_id: int
    producto_nombre: str
    promocion_id: int | None = None
    promocion_nombre: str | None = None
    cantidad: Decimal
    precio_lista_unitario: Decimal
    descuento_medio_pago_aplicado: Decimal = Decimal("0.00")
    precio_unitario_aplicado: Decimal
    subtotal: Decimal


class LineaVentaDetalleAdminResponse(LineaVentaDetallePublicResponse):
    costo_historico: Decimal


class _VentaDetalleBase(BaseModel):
    id: int
    turno_caja_id: int
    terminal_id: str
    usuario_id: int
    usuario_username: str
    cliente_id: int | None = None
    cliente_nombre: str | None = None
    fecha_hora: datetime
    tipo_precio: Literal["minorista", "mayorista"]
    total_venta: Decimal
    descuento_total_aplicado: Decimal
    estado: EstadoVenta
    anulada_por: int | None = None
    anulada_por_username: str | None = None
    anulada_en: datetime | None = None
    motivo_anulacion: str | None = None


class VentaDetallePublicResponse(_VentaDetalleBase):
    items: list[LineaVentaDetallePublicResponse]
    pagos: list[PagoVentaDetallePublicResponse]


class VentaDetalleAdminResponse(_VentaDetalleBase):
    items: list[LineaVentaDetalleAdminResponse]
    pagos: list[PagoVentaDetalleAdminResponse]

class VentaAnularRequest(BaseModel):
    motivo: str = Field(..., min_length=5, max_length=250)

    @field_validator("motivo")
    @classmethod
    def limpiar_motivo(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 5:
            raise ValueError("El motivo debe tener al menos 5 caracteres.")
        return limpio


class VentaAnularResponse(BaseModel):
    id: int
    estado: EstadoVenta
    motivo: str
    stock_revertido_items: int
    anulada_por: int
    cuenta_corriente_revertida: Decimal = Decimal("0.00")
    turno_estaba_cerrado: bool = False
