from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NivelConfianza = Literal["habilitado_fiado", "solo_saldo_favor", "bloqueado"]
MedioPagoAbono = Literal["efectivo", "transferencia", "debito", "credito_1_cuota", "qr"]
TipoMovimientoCuenta = Literal[
    "cargo_fiado",
    "abono_pago",
    "saldo_favor_devolucion",
    "uso_saldo_favor",
    "reversion_anulacion",
]
MedioPagoDevolucion = Literal["efectivo", "transferencia"]


def _limpiar_opcional(valor: str | None) -> str | None:
    if valor is None:
        return None
    limpio = valor.strip()
    return limpio or None


class ClienteCreate(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=120)
    apodo_referencia: str | None = Field(default=None, max_length=80)
    telefono: str | None = Field(default=None, max_length=30)
    nivel_confianza: NivelConfianza = "solo_saldo_favor"
    limite_credito: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v: str) -> str:
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre del cliente debe tener al menos 2 caracteres.")
        return limpio

    @field_validator("apodo_referencia", "telefono")
    @classmethod
    def normalizar_opcionales(cls, v: str | None) -> str | None:
        return _limpiar_opcional(v)


class ClienteUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    apodo_referencia: str | None = Field(default=None, max_length=80)
    telefono: str | None = Field(default=None, max_length=30)
    nivel_confianza: NivelConfianza | None = None
    limite_credito: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    activo: bool | None = None

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre del cliente debe tener al menos 2 caracteres.")
        return limpio

    @field_validator("apodo_referencia", "telefono")
    @classmethod
    def normalizar_opcionales(cls, v: str | None) -> str | None:
        return _limpiar_opcional(v)

    @model_validator(mode="after")
    def validar_update(self) -> "ClienteUpdate":
        if not self.model_fields_set:
            raise ValueError("Debés enviar al menos un campo para actualizar.")
        for campo in ("nombre", "nivel_confianza", "limite_credito", "activo"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"El campo '{campo}' no puede ser nulo.")
        return self


class ClienteResponse(BaseModel):
    id: int
    nombre: str
    apodo_referencia: str | None = None
    telefono: str | None = None
    nivel_confianza: NivelConfianza
    limite_credito: Decimal
    saldo_actual: Decimal
    activo: bool
    creado_en: datetime

    model_config = ConfigDict(from_attributes=True)


class ClienteListadoResponse(BaseModel):
    items: list[ClienteResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class MovimientoCuentaResponse(BaseModel):
    id: int
    cliente_id: int
    venta_id: int | None = None
    turno_caja_id: int
    usuario_id: int
    usuario_username: str
    tipo_movimiento: TipoMovimientoCuenta
    monto: Decimal
    saldo_resultante: Decimal
    observacion: str | None = None
    fecha_hora: datetime

    model_config = ConfigDict(from_attributes=True)


class MovimientosCuentaListadoResponse(BaseModel):
    items: list[MovimientoCuentaResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class AbonoClienteCreate(BaseModel):
    turno_caja_id: int = Field(..., gt=0)
    medio_pago: MedioPagoAbono = "efectivo"
    monto: Decimal = Field(..., gt=0, max_digits=12, decimal_places=2)
    observacion: str | None = Field(default=None, max_length=200)

    @field_validator("observacion")
    @classmethod
    def normalizar_obs(cls, v: str | None) -> str | None:
        return _limpiar_opcional(v)


class AbonoClientePublicResponse(BaseModel):
    movimiento_cuenta_id: int
    movimiento_caja_id: int
    cliente_id: int
    turno_caja_id: int
    medio_pago: str
    monto: Decimal
    saldo_anterior: Decimal
    saldo_resultante: Decimal
    fecha_hora: datetime


class AbonoClienteAdminResponse(AbonoClientePublicResponse):
    comision_pct_aplicada: Decimal


class DevolucionSaldoFavorCreate(BaseModel):
    turno_caja_id: int = Field(..., gt=0)
    medio_pago: MedioPagoDevolucion = "efectivo"
    monto: Decimal = Field(..., gt=0, max_digits=12, decimal_places=2)
    observacion: str | None = Field(default=None, max_length=200)

    @field_validator("observacion")
    @classmethod
    def normalizar_obs(cls, v: str | None) -> str | None:
        return _limpiar_opcional(v)


class DevolucionSaldoFavorResponse(BaseModel):
    movimiento_cuenta_id: int
    movimiento_caja_id: int
    cliente_id: int
    turno_caja_id: int
    medio_pago: MedioPagoDevolucion
    monto: Decimal
    saldo_anterior: Decimal
    saldo_resultante: Decimal
    fecha_hora: datetime
