from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TerminalID = Literal["PC-1", "PC-2", "PC-3"]
TipoMovimientoCajaManual = Literal["gasto_operativo", "retiro_dueno"]
MedioPagoCaja = Literal["efectivo", "transferencia", "debito", "credito_1_cuota", "qr"]
EstadoMovimientoCaja = Literal["activa", "anulada"]
EstadoTurnoCaja = Literal["abierta", "cerrada"]
TipoMovimientoCaja = Literal[
    "gasto_operativo",
    "retiro_dueno",
    "cobro_fiado",
    "saldo_favor_devolucion",
]



class AperturaCajaRequest(BaseModel):
    terminal_id: TerminalID
    monto_inicial_efectivo: Decimal = Field(default=Decimal("0.00"), ge=0)


class CierreCajaRequest(BaseModel):
    efectivo_declarado_cierre: Decimal = Field(..., ge=0)


class TurnoCajaResponse(BaseModel):
    id: int
    terminal_id: TerminalID
    usuario_id: int
    usuario_username: str | None = None
    fecha_apertura: datetime
    monto_inicial_efectivo: Decimal
    fecha_cierre: datetime | None = None
    efectivo_declarado_cierre: Decimal | None = None
    estado: EstadoTurnoCaja

    model_config = ConfigDict(from_attributes=True)


class TurnoActualResponse(TurnoCajaResponse):
    ventas_efectivo: Decimal
    gastos_y_retiros_efectivo: Decimal
    cobros_fiado_efectivo: Decimal
    devoluciones_saldo_favor_efectivo: Decimal
    efectivo_esperado: Decimal


class TurnosCajaListadoResponse(BaseModel):
    items: list[TurnoCajaResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class MovimientoCajaCreate(BaseModel):
    turno_caja_id: int = Field(..., gt=0)
    tipo_movimiento: TipoMovimientoCajaManual
    categoria_gasto: str | None = Field(default=None, max_length=50)
    descripcion: str = Field(..., min_length=3, max_length=200)
    medio_pago: MedioPagoCaja = "efectivo"
    monto: Decimal = Field(..., gt=0, max_digits=12, decimal_places=2)

    @field_validator("categoria_gasto")
    @classmethod
    def normalizar_categoria(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        return limpio or None

    @field_validator("descripcion")
    @classmethod
    def validar_descripcion(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 3:
            raise ValueError("La descripción debe tener al menos 3 caracteres.")
        return limpio


class MovimientoCajaAnularRequest(BaseModel):
    motivo: str = Field(..., min_length=5, max_length=250)

    @field_validator("motivo")
    @classmethod
    def validar_motivo(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 5:
            raise ValueError("El motivo debe tener al menos 5 caracteres.")
        return limpio


class MovimientoCajaPublicResponse(BaseModel):
    id: int
    turno_caja_id: int
    terminal_id: str | None = None
    usuario_id: int
    usuario_username: str | None = None
    tipo_movimiento: TipoMovimientoCaja
    categoria_gasto: str | None = None
    descripcion: str
    medio_pago: str
    monto: Decimal
    estado: EstadoMovimientoCaja
    movimiento_cuenta_id: int | None = None
    anulada_por: int | None = None
    anulada_en: datetime | None = None
    motivo_anulacion: str | None = None
    fecha_hora: datetime

    model_config = ConfigDict(from_attributes=True)


class MovimientoCajaAdminResponse(MovimientoCajaPublicResponse):
    comision_pct_aplicada: Decimal


class _MovimientosCajaListadoBase(BaseModel):
    total: int
    limit: int
    offset: int
    has_more: bool


class MovimientosCajaPublicListadoResponse(_MovimientosCajaListadoBase):
    items: list[MovimientoCajaPublicResponse]


class MovimientosCajaAdminListadoResponse(_MovimientosCajaListadoBase):
    items: list[MovimientoCajaAdminResponse]


class ArqueoCierreResponse(BaseModel):
    turno_id: int
    terminal_id: TerminalID
    monto_inicial_efectivo: Decimal
    ventas_efectivo: Decimal
    gastos_y_retiros_efectivo: Decimal
    cobros_fiado_efectivo: Decimal
    devoluciones_saldo_favor_efectivo: Decimal
    efectivo_esperado: Decimal
    efectivo_declarado_cierre: Decimal
    diferencia: Decimal
    estado: EstadoTurnoCaja
    fecha_cierre: datetime


class ReporteBIResponse(BaseModel):
    vista: str
    total_registros: int
    datos: list[dict[str, Any]]
