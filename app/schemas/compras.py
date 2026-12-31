from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.dates import hoy_ar

TipoComprobante = Literal["A", "B", "C", "X"]
EstadoCompra = Literal["activa", "anulada"]
EstadoPagoFiltro = Literal["pendiente", "parcial", "pagada"]
EstadoPagoCompra = Literal["pendiente", "parcial", "pagada", "no_aplica"]
MedioPagoCompra = Literal[
    "efectivo",
    "transferencia",
    "debito",
    "credito",
    "cheque",
    "otro",
]
EstadoRegistroPago = Literal["activo", "anulado"]

_TOLERANCIA_CUADRE = Decimal("0.05")


def _limpiar_texto_opcional(v: str | None) -> str | None:
    if v is None:
        return None
    limpio = v.strip()
    return limpio or None


def _limpiar_motivo_obligatorio(v: str) -> str:
    limpio = v.strip()
    if len(limpio) < 5:
        raise ValueError("El motivo debe tener al menos 5 caracteres.")
    return limpio


class PagoCompraCreate(BaseModel):
    monto: Decimal = Field(
        ...,
        gt=0,
        max_digits=12,
        decimal_places=2,
        description="Importe abonado al proveedor (total o parcial).",
    )
    fecha_pago: date = Field(default_factory=hoy_ar)
    medio_pago: MedioPagoCompra
    referencia: str | None = Field(
        default=None,
        max_length=80,
        description="N° de transferencia, recibo, cheque o comprobante (opcional).",
    )
    observacion: str | None = Field(default=None, max_length=250)

    @field_validator("referencia", "observacion")
    @classmethod
    def limpiar_opcionales(cls, v: str | None) -> str | None:
        return _limpiar_texto_opcional(v)


class PagoCompraResponse(BaseModel):
    id: int
    compra_id: int
    usuario_id: int
    usuario_username: str
    fecha_pago: date
    medio_pago: MedioPagoCompra
    monto: Decimal
    referencia: str | None = None
    observacion: str | None = None
    estado: EstadoRegistroPago
    anulado_por: int | None = None
    anulado_por_username: str | None = None
    anulado_en: datetime | None = None
    motivo_anulacion: str | None = None
    creado_en: datetime

    model_config = ConfigDict(from_attributes=True)


class PagoCompraRegistrarResponse(PagoCompraResponse):
    monto_pagado_compra: Decimal
    saldo_pendiente_compra: Decimal
    estado_pago_compra: EstadoPagoCompra


class PagoCompraAnularRequest(BaseModel):
    motivo: str = Field(..., min_length=5, max_length=250)

    @field_validator("motivo")
    @classmethod
    def limpiar_motivo(cls, v: str) -> str:
        return _limpiar_motivo_obligatorio(v)


class PagoCompraAnularResponse(BaseModel):
    id: int
    compra_id: int
    estado: EstadoRegistroPago
    anulado_por: int
    motivo_anulacion: str
    monto_pagado_compra: Decimal
    saldo_pendiente_compra: Decimal
    estado_pago_compra: EstadoPagoCompra


class ComprasResumenPagosResponse(BaseModel):
    total_saldo_pendiente: Decimal
    cantidad_pendientes: int
    cantidad_parciales: int
    cantidad_con_saldo: int
    total_vencido: Decimal
    cantidad_vencidas: int


class ItemCompraInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    cantidad: Decimal = Field(..., gt=0)
    costo_unitario_facturado: Decimal = Field(
        ...,
        ge=0,
        description="Costo unitario neto sin IVA discriminado (convención v1.9.0).",
    )


class CompraCreate(BaseModel):
    proveedor_id: int = Field(..., gt=0)
    tipo_comprobante: TipoComprobante
    numero_comprobante: str = Field(..., min_length=1, max_length=40)
    fecha_compra: date = Field(default_factory=hoy_ar)
    fecha_vencimiento: date | None = None
    subtotal_neto: Decimal = Field(
        ...,
        ge=0,
        description="Suma neta de ítems sin IVA discriminado (convención v1.9.0).",
    )
    descuento_global: Decimal = Field(default=Decimal("0.00"), ge=0)
    percepciones_iva_iibb: Decimal = Field(default=Decimal("0.00"), ge=0)
    impuestos_internos: Decimal = Field(default=Decimal("0.00"), ge=0)
    total_factura: Decimal = Field(
        ...,
        ge=0,
        description=(
            "Total neto ajustado sin IVA discriminado: "
            "subtotal_neto - descuento_global + percepciones_iva_iibb + impuestos_internos."
        ),
    )
    actualizar_precios_venta: bool = True
    pago_inicial: PagoCompraCreate | None = Field(
        default=None,
        description="Si se omite, la factura se registra como pendiente de pago.",
    )
    items: list[ItemCompraInput] = Field(..., min_length=1)

    @field_validator("numero_comprobante")
    @classmethod
    def limpiar_numero(cls, v: str) -> str:
        limpio = v.strip()
        if not limpio:
            raise ValueError("El numero_comprobante no puede estar vacío.")
        return limpio

    @model_validator(mode="after")
    def validar_cuadre_factura(self) -> "CompraCreate":
        ids = [item.producto_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("No repitas el mismo producto_id en items.")
        if (
            self.fecha_vencimiento is not None
            and self.fecha_vencimiento < self.fecha_compra
        ):
            raise ValueError(
                "fecha_vencimiento no puede ser anterior a fecha_compra."
            )
        if self.descuento_global > self.subtotal_neto:
            raise ValueError("descuento_global no puede superar subtotal_neto.")
        suma_items = sum(
            (item.cantidad * item.costo_unitario_facturado for item in self.items),
            Decimal("0.00"),
        )
        if abs(suma_items - self.subtotal_neto) > _TOLERANCIA_CUADRE:
            raise ValueError(
                f"La suma de ítems ({suma_items:.2f}) no coincide con "
                f"subtotal_neto ({self.subtotal_neto:.2f})."
            )
        total_esperado = (
            self.subtotal_neto
            - self.descuento_global
            + self.percepciones_iva_iibb
            + self.impuestos_internos
        )
        if abs(total_esperado - self.total_factura) > _TOLERANCIA_CUADRE:
            raise ValueError(
                f"El total_factura ({self.total_factura:.2f}) no cuadra con "
                f"el neto menos descuentos más impuestos ({total_esperado:.2f})."
            )
        if self.pago_inicial is not None:
            if self.total_factura == Decimal("0.00"):
                raise ValueError(
                    "No se puede registrar pago_inicial en una factura con total_factura 0."
                )
            if self.pago_inicial.monto > self.total_factura:
                raise ValueError(
                    f"El monto del pago inicial ({self.pago_inicial.monto:.2f}) no puede "
                    f"superar el total_factura ({self.total_factura:.2f})."
                )
        return self


class CompraResponse(BaseModel):
    id: int
    proveedor_id: int
    usuario_id: int
    tipo_comprobante: TipoComprobante
    numero_comprobante: str
    fecha_compra: date
    fecha_vencimiento: date | None = None
    total_factura: Decimal
    monto_pagado: Decimal
    saldo_pendiente: Decimal
    estado_pago: EstadoPagoCompra
    estado: str
    creado_en: datetime

    model_config = ConfigDict(from_attributes=True)


class CorteDesposteInput(BaseModel):
    producto_id: int = Field(..., gt=0)
    peso_obtenido_kg: Decimal = Field(..., gt=0)
    cantidad_piezas: int = Field(default=0, ge=0)
    margen_aplicado_pct: Decimal = Field(
        ...,
        gt=Decimal("-100"),
        lt=Decimal("100"),
        description="Margen sobre venta (-99.99 a 99.99; admite negativos ej. -5.00 en picada)",
    )
    precio_venta_kg_confirmado: Decimal | None = Field(
        default=None,
        ge=0,
        description="Si se omite, se usa el precio sugerido redondeado",
    )


class LoteDesposteCreate(BaseModel):
    compra_id: int | None = Field(default=None, gt=0)
    fecha_desposte: date = Field(default_factory=hoy_ar)
    peso_bruto_factura_kg: Decimal = Field(..., gt=0)
    costo_total_lote: Decimal = Field(..., gt=0)
    cortes: list[CorteDesposteInput] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validar_cortes_unicos(self) -> "LoteDesposteCreate":
        ids = [c.producto_id for c in self.cortes]
        if len(ids) != len(set(ids)):
            raise ValueError("No repitas el mismo producto_id en cortes.")
        return self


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


class CompraResumenResponse(BaseModel):
    id: int
    proveedor_id: int
    proveedor_razon_social: str
    usuario_id: int
    usuario_username: str
    tipo_comprobante: str
    numero_comprobante: str
    fecha_compra: date
    fecha_vencimiento: date | None = None
    subtotal_neto: Decimal
    descuento_global: Decimal
    percepciones_iva_iibb: Decimal
    impuestos_internos: Decimal
    total_factura: Decimal
    monto_pagado: Decimal
    saldo_pendiente: Decimal
    estado_pago: EstadoPagoCompra
    esta_vencida: bool
    cantidad_pagos: int
    estado: EstadoCompra
    cantidad_items: int
    creado_en: datetime

    model_config = ConfigDict(from_attributes=True)


class ItemCompraDetalleResponse(BaseModel):
    id: int
    producto_id: int
    producto_nombre: str
    cantidad: Decimal
    costo_unitario_facturado: Decimal
    costo_real_calculado: Decimal


class CompraDetalleResponse(CompraResumenResponse):
    anulada_por: int | None = None
    anulada_por_username: str | None = None
    anulada_en: datetime | None = None
    motivo_anulacion: str | None = None
    items: list[ItemCompraDetalleResponse]
    pagos: list[PagoCompraResponse]


class ComprasPageResponse(BaseModel):
    items: list[CompraResumenResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class LoteDesposteResumenResponse(BaseModel):
    id: int
    compra_id: int | None
    usuario_id: int
    usuario_username: str
    fecha_desposte: date
    peso_bruto_factura_kg: Decimal
    peso_limpio_vendible_kg: Decimal
    merma_kg: Decimal
    costo_total_lote: Decimal
    costo_real_kg_limpio: Decimal
    cantidad_cortes: int


class DetalleDesposteCompletoResponse(BaseModel):
    id: int
    producto_id: int
    producto_nombre: str
    peso_obtenido_kg: Decimal
    cantidad_piezas: int
    margen_aplicado_pct: Decimal
    precio_venta_kg_sugerido: Decimal
    precio_venta_kg_confirmado: Decimal


class LoteDesposteDetalleResponse(LoteDesposteResumenResponse):
    cortes: list[DetalleDesposteCompletoResponse]


class LotesDespostePageResponse(BaseModel):
    items: list[LoteDesposteResumenResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class CompraAnularRequest(BaseModel):
    motivo: str = Field(..., min_length=5, max_length=250)

    @field_validator("motivo")
    @classmethod
    def limpiar_motivo(cls, v: str) -> str:
        return _limpiar_motivo_obligatorio(v)


class CompraAnularResponse(BaseModel):
    id: int
    estado: EstadoCompra
    anulada_por: int
    motivo_anulacion: str
    stock_descontado_items: int
    precios_revertidos_items: int = 0
    precios_no_revertidos_ids: list[int] = Field(default_factory=list)
