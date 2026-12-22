from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MotivoAjusteStock = Literal[
    "merma_vencimiento",
    "desposte_hueso_grasa",
    "rotura",
    "conteo_fisico",
]


class AjusteStockCreate(BaseModel):
    producto_id: int = Field(..., gt=0)
    motivo: MotivoAjusteStock
    cantidad_ajuste: Decimal = Field(..., max_digits=12, decimal_places=3)
    observacion: str | None = Field(default=None, max_length=500)

    @field_validator("observacion")
    @classmethod
    def normalizar_obs(cls, v: str | None) -> str | None:
        if v is None:
            return None
        limpio = v.strip()
        return limpio or None

    @model_validator(mode="after")
    def validar_signo(self) -> "AjusteStockCreate":
        if self.cantidad_ajuste == 0:
            raise ValueError("cantidad_ajuste no puede ser cero.")
        if self.motivo != "conteo_fisico" and self.cantidad_ajuste > 0:
            raise ValueError(
                f"El motivo '{self.motivo}' requiere una cantidad negativa (baja de stock)."
            )
        return self


class AjusteStockResponse(BaseModel):
    id: int
    producto_id: int
    producto_nombre: str
    usuario_id: int
    usuario_username: str
    motivo: MotivoAjusteStock
    cantidad_ajuste: Decimal
    stock_resultante: Decimal | None = None
    observacion: str | None = None
    fecha_ajuste: datetime

    model_config = ConfigDict(from_attributes=True)


class AjustesStockListadoResponse(BaseModel):
    items: list[AjusteStockResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class HistorialPrecioItem(BaseModel):
    id: int
    producto_id: int
    usuario_id: int
    usuario_username: str
    compra_id: int | None = None
    costo_anterior: Decimal
    costo_nuevo: Decimal
    precio_minorista_anterior: Decimal
    precio_minorista_nuevo: Decimal
    precio_mayorista_anterior: Decimal | None = None
    precio_mayorista_nuevo: Decimal | None = None
    motivo: str
    fecha_cambio: datetime

    model_config = ConfigDict(from_attributes=True)


class HistorialPreciosListadoResponse(BaseModel):
    items: list[HistorialPrecioItem]
    total: int
    limit: int
    offset: int
    has_more: bool


class LogAuditoriaItem(BaseModel):
    id: int
    usuario_id: int | None = None
    usuario_username: str | None = None
    terminal_id: str | None = None
    accion: str
    tabla_afectada: str
    registro_id: int | None = None
    detalle_json: dict[str, Any] | None = None
    ip_origen: str | None = None
    fecha_hora: datetime

    model_config = ConfigDict(from_attributes=True)


class LogsAuditoriaListadoResponse(BaseModel):
    items: list[LogAuditoriaItem]
    total: int
    limit: int
    offset: int
    has_more: bool
